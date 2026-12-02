"""Jeu de données DEMO pour MedCall-AI.
À placer à la racine du projet et lancer : python seed_resources.py
Ne modifie pas slots, appointments ni exam_requirements.
Relançable sans créer de doublons.
"""
from src.storage.database import get_connection, initialiser_database

DOCTORS = [
    ("Dr Amira Ben Salem (DEMO)", "Radiologie"),
    ("Dr Karim Mansour (DEMO)", "Radiologie"),
]
EQUIPMENT = [
    ("IRM-01-DEMO", "IRM"),
    ("SCANNER-01-DEMO", "SCANNER"),
    ("RADIO-01-DEMO", "RADIOGRAPHIE"),
]
ROOMS = [
    ("Salle IRM 1 (DEMO)", "IRM"),
    ("Salle scanner 1 (DEMO)", "SCANNER"),
    ("Salle radiographie 1 (DEMO)", "RADIOGRAPHIE"),
]


def main():
    initialiser_database()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        for full_name, specialty in DOCTORS:
            row = conn.execute(
                "SELECT doctor_id FROM doctors WHERE full_name = ? AND specialty = ?",
                (full_name, specialty),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO doctors(full_name, specialty) VALUES (?, ?)",
                    (full_name, specialty),
                )

        for name, modality in EQUIPMENT:
            conn.execute(
                "INSERT OR IGNORE INTO equipment(name, modality) VALUES (?, ?)",
                (name, modality),
            )

        for name, room_type in ROOMS:
            conn.execute(
                "INSERT OR IGNORE INTO rooms(name, room_type) VALUES (?, ?)",
                (name, room_type),
            )

        # Deux plannings DEMO du lundi au vendredi, en heures locales.
        for full_name, specialty in DOCTORS:
            doctor = conn.execute(
                "SELECT doctor_id FROM doctors WHERE full_name = ? AND specialty = ?",
                (full_name, specialty),
            ).fetchone()
            for weekday in range(1, 6):
                interval = ("08:00", "13:00") if "Amira" in full_name else ("13:00", "18:00")
                conn.execute(
                    """INSERT OR IGNORE INTO doctor_schedules
                       (doctor_id, weekday, start_time, end_time)
                       VALUES (?, ?, ?, ?)""",
                    (doctor["doctor_id"], weekday, *interval),
                )
        conn.commit()

        for table in ("doctors", "doctor_schedules", "equipment", "rooms",
                      "doctor_unavailability", "exam_requirements", "appointment_resources",
                      "appointments", "slots"):
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count}")
        print("\nIMPORTANT : les ressources sont DEMO et ne filtrent pas encore les créneaux.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
