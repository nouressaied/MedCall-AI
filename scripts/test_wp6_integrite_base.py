"""Read-only inspection/snapshot for the REAL calendar. No schema changes, no writes.
Usage: python -m scripts.test_wp6_integrite_base --snapshot
       python -m scripts.test_wp6_integrite_base --verify
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'database' / 'medcall.db'
SNAPSHOT = ROOT / '.wp6_test_results' / 'calendrier_before.json'


def get_summary():
    if not DB.is_file():
        raise FileNotFoundError(f'La base réelle est absente : {DB}')
    # SQLite mode=ro guarantees this test cannot update the database.
    conn = sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        check = conn.execute('PRAGMA integrity_check').fetchone()[0]
        if check != 'ok':
            raise RuntimeError('PRAGMA integrity_check échoué : ' + str(check))
        summary = {'integrity': check}
        for table in ('appointments', 'appointment_cancellations'):
            summary[table] = conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
        # Fingerprints for actual records, not backups or auto-generated slots.
        rows = conn.execute(
            'SELECT appointment_id, slot_id, patient_name FROM appointments ORDER BY appointment_id').fetchall()
        digest = hashlib.sha256()
        for row in rows:
            digest.update(repr(tuple(row)).encode('utf-8'))
        summary['appointment_records_sha256'] = digest.hexdigest()
        return summary
    finally:
        conn.close()


def main():
    p = argparse.ArgumentParser(description='Audit SQLite en lecture seule')
    m = p.add_mutually_exclusive_group(required=True)
    m.add_argument('--snapshot', action='store_true')
    m.add_argument('--verify', action='store_true')
    a = p.parse_args()
    state = get_summary()
    if a.snapshot:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        print('[BASE RO] Snapshot local créé:', SNAPSHOT)
        print('[BASE RO] Rendez-vous:', state['appointments'], '| Annulations:', state['appointment_cancellations'])
    else:
        if not SNAPSHOT.exists():
            raise RuntimeError('Snapshot manquant : lancez --snapshot avant les tests')
        previous = json.loads(SNAPSHOT.read_text(encoding='utf-8'))
        if state != previous:
            raise AssertionError('La base a changé depuis le snapshot ! Vérifiez les différences (aucune modification par ce script).')
        print('[BASE RO] OK : intégrité, nombre de RDV et enregistrements inchangés')


if __name__ == '__main__':
    main()
