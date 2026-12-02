"""WP6 non-destructive regression suite. Run with Python from project root.
Does not invoke app.py, Ollama, Whisper or live database mutation.
"""
from __future__ import annotations
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_MODULES = [
    'scripts.test_wp6_final_contrat',
    'scripts.test_wp6_phase3',
    'scripts.test_wp6_contexte_interruptions',
    'scripts.test_wp6_exclusions',
    'scripts.test_wp6_calendrier_intelligent',
    'scripts.test_wp6_proposition_naturelle',
    'scripts.test_wp6_sqlite_isole',
]


def main():
    failures, skipped = [], []
    for name in TEST_MODULES:
        filename = ROOT / (name.replace('.', '/') + '.py')
        print('\n' + '=' * 70, '\nTEST', name, flush=True)
        if not filename.is_file():
            skipped.append(name)
            print('[ABSENT] Fichier de test non installé')
            continue
        run = subprocess.run([sys.executable, '-m', name], cwd=ROOT, check=False)
        if run.returncode:
            failures.append(name)
    print('\n' + '=' * 70)
    print('SUITES:', len(TEST_MODULES), '| OK:', len(TEST_MODULES)-len(failures)-len(skipped),
          '| ECHEC:', len(failures), '| ABSENT:', len(skipped))
    if failures:
        print('ÉCHECS:', ', '.join(failures))
    if skipped:
        print('ABSENTS:', ', '.join(skipped))
    print('ATTENTION : tests isolés. L’intégration vocale et le flux de confirmation finale'
          ' nécessitent encore les vérifications complémentaires décrites dans le guide.')
    return 1 if failures or skipped else 0

if __name__ == '__main__':
    raise SystemExit(main())
