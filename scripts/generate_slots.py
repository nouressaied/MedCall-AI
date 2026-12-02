
import csv
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parents[1]

CATALOGUE = BASE_DIR / "data" / "catalogue_examens.csv"
DATABASE = BASE_DIR / "data" / "database" / "medcall.db"

TIMEZONE = ZoneInfo("Africa/Tunis")

# Horaires fictifs proposés par le centre
HORAIRES = ["09:00", "11:00", "14:00", "16:00"]

# Nombre de jours à préparer
NB_JOURS = 14


def charger_examens():
    with CATALOGUE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        return list(csv.DictReader(fichier))


def generer_creneaux():
    examens = charger_examens()

    aujourd_hui = datetime.now(TIMEZONE).date()

    connection = sqlite3.connect(DATABASE)

    ajoutes = 0

    try:
        for decalage in range(1, NB_JOURS + 1):
            jour = aujourd_hui + timedelta(days=decalage)

            # Pas de créneaux le dimanche
            if jour.weekday() == 6:
                continue

            for examen in examens:
                for heure in HORAIRES:
                    curseur = connection.execute(
                        """
                        INSERT OR IGNORE INTO slots (
                            exam_id,
                            slot_date,
                            slot_time,
                            status
                        )
                        VALUES (?, ?, ?, 'AVAILABLE')
                        """,
                        (
                            examen["exam_id"],
                            jour.isoformat(),
                            heure
                        )
                    )

                    ajoutes += curseur.rowcount

        connection.commit()

    finally:
        connection.close()

    print("\n=== GENERATION DES CRENEAUX ===")
    print("Examens du catalogue :", len(examens))
    print("Nouveaux créneaux ajoutés :", ajoutes)
    print("Calendrier fictif préparé.")


if __name__ == "__main__":
    generer_creneaux()
