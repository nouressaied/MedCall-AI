"""Validation du correctif WP4 : sans réseau, sans modification SQLite."""
from unittest.mock import patch
from src.exams.intelligent_resolver import resoudre_examen

CASES = [
    ('Je voudrais une IRM du genou gauche.', 'EX002', 'PENDING_CONFIRMATION', False),
    ('Je voudrais un coroscaner.', 'EX141', 'PENDING_CONFIRMATION', False),
    ('Je voudrais un uroscaner.', 'EX144', 'PENDING_CONFIRMATION', False),
    ('Je voudrais un scaner thoracique.', 'EX079', 'PENDING_CONFIRMATION', False),
    ('Je souhaite réserver une IRN du genou gauche.', 'EX002', 'PENDING_CONFIRMATION', True),
    ("J'ai mal au genou, quel examen dois-je passer ?", None, 'NEED_CLARIFICATION', False),
    ('Je voudrais une IRN du genou.', None, 'NEED_CLARIFICATION', False),
    ('Je veux une IRM du genou.', None, 'NEED_CLARIFICATION', False),
    ('Je veux un scanner des voies urinaires.', None, 'NEED_CLARIFICATION', False),
]


def main():
    ok = 0
    for q, wanted, status, expect_llm in CASES:
        with patch('src.exams.intelligent_resolver._demander_ollama', return_value={
            'modality': 'IRM', 'anatomy': 'genou', 'laterality': 'gauche'
        }) as model:
            r = resoudre_examen(q, utiliser_ollama=True)
            found = (r.get('exam') or {}).get('exam_id')
            passed = r['status'] == status and found == wanted and bool(model.call_count) == expect_llm
            ok += passed
            print(('OK' if passed else 'ECHEC'), '=>', r['status'], found or '-', 'LLM:', model.call_count, '|', q)
    print(f'Bilan : {ok}/{len(CASES)}')
    print('Aucun accès réseau ni modification de calendrier.')
    if ok != len(CASES):
        raise SystemExit(1)

if __name__ == '__main__':
    main()
