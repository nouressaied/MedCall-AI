
"""Test d'annulation sur une COPIE de la base MedCall-AI.

Ne modifie jamais la base principale.
Ne constitue pas une vérification d'identité patient.
"""

import sqlite3
from pathlib import Path

from src.storage.database import DB_PATH


BASE_DIR = Path(__file__).resolve().parents[1]

TEST_DB = (
    BASE_DIR
    / "data"
    / "database"
    / "backups"
    / "test_annulation_11.db"
)

APPOINTMENT_ID = 11


def creer_copie_test():
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)

    if not DB_PATH.is_file():
        raise FileNotFoundError(
            f"Base principale introuvable : {DB_PATH}"
        )

    # Supprimer uniquement une ancienne copie de test.
    if TEST_DB.exists():
        TEST_DB.unlink()

    with sqlite3.connect(DB_PATH) as source:
        with sqlite3.connect(TEST_DB) as destination:
            source.backup(destination)

    print("Copie de test créée :", TEST_DB)


def annuler_dans_copie():
    conn = sqlite3.connect(TEST_DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        conn.execute("BEGIN IMMEDIATE")

        rendez_vous = conn.execute(
            """
            SELECT
                a.appointment_id,
                a.slot_id,
                a.patient_name,
                a.created_at,
                s.exam_id,
                s.slot_date,
                s.slot_time,
                s.status AS slot_status
            FROM appointments a
            JOIN slots s ON s.slot_id = a.slot_id
            WHERE a.appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        ).fetchone()

        if rendez_vous is None:
            raise ValueError(
                "Rendez-vous de test introuvable."
            )

        if rendez_vous["slot_status"] != "BOOKED":
            raise ValueError(
                "Le créneau n'est pas réservé."
            )

        print("\n=== AVANT ANNULATION ===")
        print("Rendez-vous :", rendez_vous["appointment_id"])
        print("Créneau :", rendez_vous["slot_id"])
        print("Statut :", rendez_vous["slot_status"])

        # Historique distinct des réservations actives.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS
            appointment_cancellations (
                cancellation_id INTEGER
                    PRIMARY KEY AUTOINCREMENT,
                original_appointment_id INTEGER NOT NULL,
                original_slot_id INTEGER NOT NULL,
                patient_name TEXT NOT NULL,
                exam_id TEXT NOT NULL,
                slot_date TEXT NOT NULL,
                slot_time TEXT NOT NULL,
                cancelled_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Archiver les informations avant suppression.
        conn.execute(
            """
            INSERT INTO appointment_cancellations (
                original_appointment_id,
                original_slot_id,
                patient_name,
                exam_id,
                slot_date,
                slot_time
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                rendez_vous["appointment_id"],
                rendez_vous["slot_id"],
                rendez_vous["patient_name"],
                rendez_vous["exam_id"],
                rendez_vous["slot_date"],
                rendez_vous["slot_time"]
            )
        )

        # Libérer les ressources affectées.
        conn.execute(
            """
            DELETE FROM appointment_resources
            WHERE appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        )

        # Supprimer la réservation active.
        suppression = conn.execute(
            """
            DELETE FROM appointments
            WHERE appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        )

        if suppression.rowcount != 1:
            raise RuntimeError(
                "La suppression a échoué."
            )

        # Remettre le créneau à AVAILABLE.
        liberation = conn.execute(
            """
            UPDATE slots
            SET status = 'AVAILABLE'
            WHERE slot_id = ?
              AND status = 'BOOKED'
            """,
            (rendez_vous["slot_id"],)
        )

        if liberation.rowcount != 1:
            raise RuntimeError(
                "La libération du créneau a échoué."
            )

        conn.commit()

        statut = conn.execute(
            """
            SELECT status
            FROM slots
            WHERE slot_id = ?
            """,
            (rendez_vous["slot_id"],)
        ).fetchone()["status"]

        historique = conn.execute(
            """
            SELECT COUNT(*)
            FROM appointment_cancellations
            WHERE original_appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        ).fetchone()[0]

        encore_present = conn.execute(
            """
            SELECT COUNT(*)
            FROM appointments
            WHERE appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        ).fetchone()[0]

        print("\n=== APRES ANNULATION (COPIE) ===")
        print("Statut du créneau :", statut)
        print("Entrées dans l'historique :", historique)
        print("Réservation encore active :", encore_present)

        assert statut == "AVAILABLE"
        assert historique == 1
        assert encore_present == 0

        print("\nTEST ANNULATION : REUSSI")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def verifier_base_principale():
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            """
            SELECT s.status
            FROM appointments a
            JOIN slots s ON s.slot_id = a.slot_id
            WHERE a.appointment_id = ?
            """,
            (APPOINTMENT_ID,)
        ).fetchone()

    assert row is not None
    assert row[0] == "BOOKED"

    print("Base principale inchangée : OUI")


if __name__ == "__main__":
    creer_copie_test()
    annuler_dans_copie()
    verifier_base_principale()

