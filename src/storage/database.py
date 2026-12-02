"""Base SQLite MedCall-AI — migration additive sans perte de données.

Compatible avec les modules existants : slots et appointments ne sont pas
recréées et leurs colonnes originales restent inchangées.

Les tables de ressources préparent la gestion future des médecins, appareils,
salles et conflits horaires. Leur création seule n'active pas ces contrôles :
le moteur de disponibilité et booking.py devront ensuite les utiliser.
"""

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "database" / "medcall.db"

# Politique future de réservation : à faire appliquer par le calendrier et l'API.
HORIZON_RESERVATION_JOURS = 90


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


def initialiser_database():
    """Crée les tables absentes, sans supprimer les données existantes.

    À exécuter après sauvegarde du fichier medcall.db.
    Une migration SQLite est transactionnelle : échec => rollback.
    """
    with get_connection() as conn:
        conn.execute("""
CREATE TABLE IF NOT EXISTS center_closures (
    closure_date TEXT PRIMARY KEY,
    reason TEXT NOT NULL
)
""")

        # 1) Tables historiques : structure STRICTEMENT conservée.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS slots (
                slot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id TEXT NOT NULL,
                slot_date TEXT NOT NULL,
                slot_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'AVAILABLE'
                    CHECK(status IN ('AVAILABLE', 'BOOKED')),
                UNIQUE(exam_id, slot_date, slot_time)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS appointments (
                appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                slot_id INTEGER NOT NULL UNIQUE,
                patient_name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(slot_id) REFERENCES slots(slot_id)
            )
        """)

        # 2) Référentiel médical : données à saisir ultérieurement.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS doctors (
                doctor_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                specialty TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Jour de semaine ISO : lundi=1 ... dimanche=7.
        # Une même personne peut avoir plusieurs plages le même jour.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS doctor_schedules (
                schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                doctor_id INTEGER NOT NULL,
                weekday INTEGER NOT NULL CHECK(weekday BETWEEN 1 AND 7),
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                CHECK(start_time < end_time),
                UNIQUE(doctor_id, weekday, start_time, end_time),
                FOREIGN KEY(doctor_id) REFERENCES doctors(doctor_id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS doctor_unavailability (
                unavailability_id INTEGER PRIMARY KEY AUTOINCREMENT,
                doctor_id INTEGER NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT NOT NULL,
                reason TEXT,
                CHECK(start_at < end_at),
                FOREIGN KEY(doctor_id) REFERENCES doctors(doctor_id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS equipment (
                equipment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                modality TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS rooms (
                room_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                room_type TEXT,
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))
            )
        """)

        # Pas de clé étrangère vers un catalogue d'examens externe à SQLite.
        # Le type d'appareil, la salle et le médecin sont des contraintes métier
        # à exploiter dans le futur moteur de disponibilité.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS exam_requirements (
                exam_id TEXT PRIMARY KEY,
                duration_minutes INTEGER NOT NULL DEFAULT 30
                    CHECK(duration_minutes BETWEEN 1 AND 480),
                modality TEXT,
                required_equipment_modality TEXT,
                required_room_type TEXT,
                requires_doctor INTEGER NOT NULL DEFAULT 0
                    CHECK(requires_doctor IN (0, 1))
            )
        """)

        # Attribution effective de ressources à un rendez-vous confirmé.
        # Chaque rendez-vous ne peut avoir qu'un seul ensemble de ressources.
        # Les collisions temporelles entre rendez-vous (y compris les durées)
        # doivent être vérifiées atomiquement dans booking.py avant insertion.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS appointment_resources (
                appointment_id INTEGER PRIMARY KEY,
                doctor_id INTEGER,
                equipment_id INTEGER,
                room_id INTEGER,
                FOREIGN KEY(appointment_id) REFERENCES appointments(appointment_id)
                    ON DELETE CASCADE,
                FOREIGN KEY(doctor_id) REFERENCES doctors(doctor_id),
                FOREIGN KEY(equipment_id) REFERENCES equipment(equipment_id),
                FOREIGN KEY(room_id) REFERENCES rooms(room_id)
            )
        """)

        # Index pour accélérer les recherches de disponibilités.
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_slots_exam_date_status
            ON slots (exam_id, slot_date, status, slot_time)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_doctor_schedules_day
            ON doctor_schedules (doctor_id, weekday, start_time)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_doctor_unavailability_period
            ON doctor_unavailability (doctor_id, start_at, end_at)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_appointment_resources_doctor
            ON appointment_resources (doctor_id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_appointment_resources_equipment
            ON appointment_resources (equipment_id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_appointment_resources_room
            ON appointment_resources (room_id)
        """)
        conn.commit()


if __name__ == "__main__":
    initialiser_database()
    print("\n=== DATABASE MEDCALL-AI ===")
    print("Schéma initialisé / étendu sans suppression de données.")
    print("Chemin :", DB_PATH)
    with get_connection() as conn:
        tables = conn.execute("""
            SELECT name FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()
        nb_rdv = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
        nb_slots = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
    print("Tables :", [row["name"] for row in tables])
    print("Créneaux existants :", nb_slots)
    print("Rendez-vous existants :", nb_rdv)
    print("Horizon cible des réservations :", HORIZON_RESERVATION_JOURS, "jours")
