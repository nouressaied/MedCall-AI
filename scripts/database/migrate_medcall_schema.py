"""Migration non destructive de MedCall-AI vers la gestion des RDV existants.

Lancer depuis la racine du projet, application fermee :
    python migrate_medcall_schema.py

Modifie uniquement data/database/medcall.db apres sauvegarde, avec confirmation.
N'annule aucun RDV et ne libere aucun creneau.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

DB = Path('data/database/medcall.db').resolve()


def main():
    if not DB.is_file():
        raise SystemExit(f'Base introuvable : {DB}')
    print('Base principale :', DB)
    rep = input('Pour migrer la base principale, taper MIGRER MEDCALL : ').strip()
    if rep != 'MIGRER MEDCALL':
        raise SystemExit('Migration annulee : aucune modification.')

    backup = DB.with_name(f'{DB.stem}_avant_migration_{datetime.now():%Y%m%d_%H%M%S}.db')
    with sqlite3.connect(str(DB), timeout=30) as source:
        with sqlite3.connect(str(backup), timeout=30) as target:
            source.backup(target)
    print('Sauvegarde creee :', backup)

    with sqlite3.connect(str(DB), timeout=30) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=30000')
        before = conn.execute('SELECT COUNT(*) FROM appointments').fetchone()[0]
        booked_before = conn.execute("SELECT COUNT(*) FROM slots WHERE status='BOOKED'").fetchone()[0]
        integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
        fk_problems = conn.execute('PRAGMA foreign_key_check').fetchall()
        if integrity != 'ok' or fk_problems:
            raise RuntimeError(f'Integrite non valide avant migration: {integrity}; FKs={fk_problems[:5]}')

        # Ne modifie PAS les tables d'agenda actuelles : les fonctions de
        # reservation et de ressources continuent de marcher sans changement.
        conn.execute('BEGIN IMMEDIATE')
        try:
            statements = [
                """CREATE TABLE IF NOT EXISTS appointment_cancellations (
                    cancellation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_appointment_id INTEGER NOT NULL UNIQUE,
                    original_slot_id INTEGER NOT NULL,
                    patient_name TEXT NOT NULL,
                    exam_id TEXT NOT NULL,
                    slot_date TEXT NOT NULL,
                    slot_time TEXT NOT NULL,
                    original_created_at TEXT,
                    cancelled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    reason TEXT,
                    verification_method TEXT NOT NULL,
                    doctor_id INTEGER,
                    equipment_id INTEGER,
                    room_id INTEGER
                )""",
                """CREATE INDEX IF NOT EXISTS idx_cancel_patient_date
                ON appointment_cancellations(patient_name, slot_date)""",
                # Un code unique par NOUVEAU rendez-vous, sauvegarde sous forme de hash.
                # Ne PAS activer l'annulation des anciens RDV sans verification.
                """CREATE TABLE IF NOT EXISTS appointment_verifications (
                    appointment_id INTEGER PRIMARY KEY,
                    secret_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until TEXT,
                    FOREIGN KEY(appointment_id)
                      REFERENCES appointments(appointment_id) ON DELETE CASCADE
                )""",
            ]
            for statement in statements:
                conn.execute(statement)
            after = conn.execute('SELECT COUNT(*) FROM appointments').fetchone()[0]
            booked_after = conn.execute("SELECT COUNT(*) FROM slots WHERE status='BOOKED'").fetchone()[0]
            assert (before, booked_before) == (after, booked_after), 'Nombre de RDV ou de creneaux modifie !'
            integrity_after = conn.execute('PRAGMA integrity_check').fetchone()[0]
            fk_after = conn.execute('PRAGMA foreign_key_check').fetchall()
            if integrity_after != 'ok' or fk_after:
                raise RuntimeError(f'Integrite non valide apres migration: {integrity_after}; FKs={fk_after[:5]}')
            conn.commit()
        except Exception:
            conn.rollback()
            print('ATTENTION : verifier la base ; sauvegarde disponible :', backup)
            raise

    print('MIGRATION OK — rendez-vous preserves :', before)
    print('Creneaux BOOKED preserves :', booked_before)
    print('Nouvelles tables : appointment_cancellations, appointment_verifications')
    print('Aucune annulation automatique activee par cette migration.')
    print('IMPORTANT : les anciens RDV ne disposent pas encore de code patient.')


if __name__ == '__main__':
    main()
