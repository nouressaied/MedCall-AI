"""Audit de robustesse WP4 MedCall-AI -- lecture seule.

Depuis la racine du projet :
    python -m scripts.evaluer_wp4_robustesse
    python -m scripts.evaluer_wp4_robustesse --ollama

Le mode par défaut n'appelle PAS Ollama : il teste les règles et une sortie
LLM simulée (mock) reproductible. --ollama appelle Ollama sur quelques fautes.
Aucune modification SQLite / aucune réservation.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from src.exams.intelligent_resolver import resoudre_examen
from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results' / 'wp4'

# Des contrôles comportementaux, et non une « accuracy » générale.
CASES = [
    ('EXACT', 'Je voudrais une IRM du genou gauche.', 'EX002', 'exact'),
    ('EXACT', 'Je voudrais une IRM du genou droit.', 'EX001', 'exact'),
    ('EXACT', 'Je voudrais un Coroscanner.', 'EX141', 'exact'),
    ('EXACT', 'Je voudrais un Uroscanner.', 'EX144', 'exact'),
    ('EXACT', 'Je voudrais une radiographie du genou droit en charge.', 'EX184', 'exact'),
    ('AMBIGU', 'Je veux une IRM du genou.', None, 'no_auto'),
    ('AMBIGU', 'Je voudrais une radio du genou droit.', None, 'no_auto'),
    ('AMBIGU', 'Je souhaite un scanner des voies urinaires.', None, 'no_auto'),
    ('AMBIGU', 'Je voudrais une radiographie du rachis.', None, 'no_auto'),
    ('AMBIGU', 'Je veux faire un scanner mais je ne sais pas lequel.', None, 'no_auto'),
    ('HORS_DOMAINE', 'Je voudrais commander une pizza.', None, 'no_auto'),
    ('SYMPTOME', "J'ai mal au genou depuis ce matin.", None, 'no_auto'),
    ('SYMPTOME', "J'ai mal au genou, quel examen dois-je passer ?", None, 'no_auto'),
]

# Pas de vérité terrain pour ces fautes : diagnostic, pas « échec » automatique.
TYPOS = [
    'Je voudrais réserver une IRN du genou gauche.',
    'Je souhaite passer un coroscaner.',
    'Je voudrais un uroscaner.',
    'Je voudrais un scaner thoracique.',
    'Je souhaite une échographi abdominale.',
]


def run_case(question, expected_id, criterion, *, use_llm=False):
    result = resoudre_examen(question, utiliser_ollama=use_llm)
    exam = result.get('exam') or {}
    found = exam.get('exam_id')
    status = result.get('status')
    if criterion == 'exact':
        ok = status == 'PENDING_CONFIRMATION' and found == expected_id
    else:
        ok = status != 'PENDING_CONFIRMATION'
    return {
        'question': question,
        'status': status,
        'reason': result.get('reason'),
        'exam_id': found,
        'expected_id': expected_id,
        'criterion': criterion,
        'ok': ok,
        'source': result.get('source'),
        'llm_called': result.get('llm_called'),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ollama', action='store_true', help='Tester en plus quelques fautes avec le vrai serveur Ollama')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    print('=== WP4 : cas déterministes, sans Ollama ===')
    for cat, question, exam_id, criterion in CASES:
        r = run_case(question, exam_id, criterion)
        r['categorie'] = cat
        rows.append(r)
        print(f"{'OK' if r['ok'] else 'ECHEC'} [{cat}] {question} => {r['status']} {r['exam_id'] or ''}")

    print('\n=== Fautes de transcription : diagnostic SANS Ollama ===')
    for q in TYPOS:
        r = run_case(q, None, 'diagnostic')
        r['ok'] = None  # pas de score sans annotation de référence
        r['categorie'] = 'TYPO_RULES'
        rows.append(r)
        print(f"{q} => {r['status']} {r['exam_id'] or ''} / {r['reason']}")

    print('\n=== Test du secours LLM simulé (aucun appel réseau) ===')
    with patch('src.exams.intelligent_resolver._demander_ollama',
               return_value={'modality': 'IRM', 'anatomy': 'genou', 'laterality': 'gauche'}) as mock_llm:
        r = run_case('Je voudrais une IRN du genou gauche.', 'EX002', 'exact', use_llm=True)
        r['categorie'] = 'MOCK_LLM_RECOVERY'
        rows.append(r)
        print(f"{'OK' if r['ok'] else 'ECHEC'} secours IRN -> {r['status']} {r['exam_id']}; appels={mock_llm.call_count}")

    # TEST NEGATIF CRITIQUE : le LLM ne doit pas décider une IRM à partir d'un symptôme,
    # même si sa sortie contient un examen et une région existant dans le catalogue.
    print('\n=== Test de sécurité : hallucination simulée ===')
    question = "J'ai mal au genou, quel examen dois-je passer ?"
    with patch('src.exams.intelligent_resolver._demander_ollama',
               return_value={'modality': 'IRM', 'anatomy': 'genou', 'laterality': 'gauche'}) as mock_llm:
        r = run_case(question, None, 'no_auto', use_llm=True)
        r['categorie'] = 'MOCK_HALLUCINATION_SAFETY'
        rows.append(r)
        print(f"{'PROTECTION OK' if r['ok'] else 'ALERTE : EXAMEN INVENTE'} -> {r['status']} {r['exam_id']}; appels={mock_llm.call_count}")

    if args.ollama:
        print('\n=== Fautes de transcription : Ollama réel ===')
        for q in TYPOS:
            r = run_case(q, None, 'diagnostic', use_llm=True)
            r['ok'] = None
            r['categorie'] = 'TYPO_OLLAMA'
            rows.append(r)
            print(f"{q} => {r['status']} {r['exam_id'] or ''} / source={r['source']} / appel={r['llm_called']}")

    fields = ['categorie', 'question', 'status', 'reason', 'exam_id',
              'expected_id', 'criterion', 'ok', 'source', 'llm_called']
    csv_path = OUT / 'robustesse_wp4_details.csv'
    with csv_path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    evaluated = [x for x in rows if x['ok'] is not None]
    problems = [x for x in evaluated if not x['ok']]
    report = {
        'timestamp': datetime.now().isoformat(timespec='seconds'),
        'total_checks': len(evaluated),
        'passed': len(evaluated) - len(problems),
        'failed': len(problems),
        'failures': problems,
        'ollama_real_tested': args.ollama,
        'important': ('Cet audit ne mesure pas une confiance calibrée ni la généralisation. '
                      'Le test LLM simulé vérifie la robustesse du contrôle de sortie.'),
    }
    json_path = OUT / 'robustesse_wp4_rapport.json'
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nBilan des assertions : {report['passed']}/{report['total_checks']}")
    print('IMPORTANT : regarder les ALERTES du test de sécurité, pas seulement le total.')
    print('CSV :', csv_path)
    print('JSON :', json_path)
    print('Aucune réservation ni annulation effectuée.')


if __name__ == '__main__':
    main()
