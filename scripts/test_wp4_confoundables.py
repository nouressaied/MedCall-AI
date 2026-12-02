"""WP4 — audit des paires confondables. Lecture seule; aucun appel LLM/SQLite.

Lancer : python -m scripts.test_wp4_confoundables
Rapport: results/wp4/confondables_tests.json
"""
import csv
import json
from collections import defaultdict
from pathlib import Path
from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import normaliser, rechercher_examen_par_entites

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / 'data' / 'catalogue_examens.csv'
OUTPUT = ROOT / 'results' / 'wp4' / 'confondables_tests.json'


def evaluer(question, attendu=None):
    entites = extraire_entites(question)
    resultat = rechercher_examen_par_entites(entites, question=question)
    examen = resultat.get('exam') or {}
    obtenu = examen.get('exam_id')
    statut = resultat.get('status')
    return {'question': question, 'attendu': attendu, 'obtenu': obtenu,
            'statut': statut, 'raison': resultat.get('reason'),
            'entites': {k: entites.get(k) for k in ('modality', 'anatomy', 'laterality')},
            'reussi': (statut == 'PENDING_CONFIRMATION' and obtenu == attendu) if attendu else None,
            'candidats': [x.get('exam_id') for x in resultat.get('candidates', [])]}


def main():
    with CATALOGUE.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    groups = defaultdict(list)
    for e in rows:
        groups[tuple(normaliser(e[k]) for k in ('modalite','region','lateralite'))].append(e)
    groups = {k:v for k,v in groups.items() if len(v)>1}
    exacts = []
    for group in groups.values():
        for e in group:
            # Phrase naturelle, contrairement à l'audit précédent sur les seuls noms exacts.
            exacts.append(evaluer('Je voudrais ' + e['nom_examen'] + '.', e['exam_id']))
    exploratoires = [
        'Je voudrais une radio du genou droit.',
        'Je voudrais une radiographie du genou droit en charge.',
        'Je souhaite une IRM de la cuisse droite.',
        'Je souhaite une IRM des parties molles de la cuisse droite.',
        'Je voudrais un scanner thoracique.',
        'Je voudrais un scanner thoracique haute résolution.',
        'Je souhaite un scanner des voies urinaires.',
        'Je voudrais un uroscanner.',
        'Je voudrais une radiographie du rachis.',
        'Je voudrais une radiographie du bassin en charge.',
        'Je voudrais une radio du genou.',
        'Je souhaite un scanner mais je ne sais pas lequel.',
        'Je veux une IRM de la jambe.',
    ]
    probes = [evaluer(q) for q in exploratoires]
    payload = {'nb_groupes': len(groups), 'nb_tests_precis': len(exacts),
               'reussites_precises': sum(x['reussi'] for x in exacts),
               'tests_precis': exacts, 'formulations_exploratoires': probes,
               'note': 'Les formulations exploratoires ne sont pas notées automatiquement. Examiner leurs résultats pour décider des clarifications nécessaires.',
               'mode': 'READ_ONLY_NO_LLM_NO_SQLITE'}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Paires confondables : {len(groups)} groupes')
    print(f'Phrases précises : {payload["reussites_precises"]}/{len(exacts)} identifiées correctement')
    print('\nÉCHECS sur phrases précises :')
    failures = [x for x in exacts if not x['reussi']]
    if not failures: print('Aucun')
    for r in failures:
        print(f'  {r["question"]} | attendu={r["attendu"]} obtenu={r["obtenu"]} statut={r["statut"]}')
    print('\nFORMULATIONS À EXAMINER (diagnostic, pas erreurs automatiques) :')
    for r in probes:
        print(f'  {r["question"]} -> {r["statut"]} {r["obtenu"] or ""} ({r["raison"]})')
    print(f'\nRapport : {OUTPUT}')
    print('Aucune réservation ni annulation effectuée.')

if __name__ == '__main__':
    main()
