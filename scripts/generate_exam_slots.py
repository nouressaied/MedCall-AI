
"""Génération sécurisée des créneaux des 102 examens standards.

- Même base SQLite que les réservations existantes.
- Horizon limité à 90 jours maximum.
- Respect des horaires du centre.
- Aucune suppression de rendez-vous ou de créneau.
- Aucune activation des 26 protocoles particuliers.
- Prévisualisation par défaut.
"""

import argparse
import csv
import sqlite3

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src.storage.database import (
    get_connection,
    HORIZON_RESERVATION_JOURS,
)

from src.storage.calendar import horaires_autorises


TZ = ZoneInfo("Africa/Tunis")

SOURCE = Path(
    "data/configuration_examens_validation_demo.csv"
)

BACKUP_DIR = Path("data/database/backups")

DUREES_DEMO = {
    "IRM": 30,
    "SCANNER": 20,
    "RADIOGRAPHIE": 15,
    "ECHOGRAPHIE": 20,
}


def charger_examens():
    with SOURCE.open(
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        lignes = list(csv.DictReader(fichier))

    ids = [ligne["exam_id"] for ligne in lignes]

    if len(lignes) != 102 or len(set(ids)) != 102:
        raise ValueError(
            "Il faut exactement 102 examens distincts."
        )

    for ligne in lignes:
        modalite = ligne["modalite"].upper()

        if ligne["validation"] != "PROPOSITION_DEMO":
            raise ValueError(
                f"Statut invalide : {ligne['exam_id']}"
            )

        if (
            modalite not in DUREES_DEMO
            or ligne["required_equipment_modality"] != modalite
            or ligne["required_room_type"] != modalite
            or int(ligne["duration_minutes"])
                != DUREES_DEMO[modalite]
            or ligne["requires_doctor"] != "0"
        ):
            raise ValueError(
                f"Configuration incohérente : {ligne['exam_id']}"
            )

    return lignes


def verifier_configurations(conn, examens):
    for examen in examens:
        exam_id = examen["exam_id"]

        regle = conn.execute(
            """
            SELECT duration_minutes,
                   required_equipment_modality,
                   required_room_type,
                   requires_doctor
            FROM exam_requirements
            WHERE exam_id = ?
            """,
            (exam_id,)
        ).fetchone()

        if regle is None:
            raise ValueError(
                f"Examen absent : {exam_id}"
            )

        if (
            regle["duration_minutes"]
                != int(examen["duration_minutes"])
            or regle["required_equipment_modality"]
                != examen["required_equipment_modality"]
            or regle["required_room_type"]
                != examen["required_room_type"]
            or regle["requires_doctor"] != 0
        ):
            raise ValueError(
                f"Examen non configuré correctement : {exam_id}"
            )


def sauvegarder(conn):
    BACKUP_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    nom = (
        "medcall_avant_creneaux_"
        + datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )
        + ".db"
    )

    destination = BACKUP_DIR / nom

    with sqlite3.connect(destination) as backup:
        conn.backup(backup)

    return destination


def generer_candidats(examens):
    aujourd_hui = datetime.now(TZ).date()

    horizon = min(
        90,
        HORIZON_RESERVATION_JOURS
    )

    fin = aujourd_hui + timedelta(days=horizon)

    candidats = []

    jour = aujourd_hui

    while jour <= fin:
        heures = horaires_autorises(jour)

        for examen in examens:
            duree = int(
                examen["duration_minutes"]
            )

            for heure in heures:
                debut = datetime.strptime(
                    heure, "%H:%M"
                )

                fin_examen = debut + timedelta(
                    minutes=duree
                )

                # Aucun examen après la fermeture.
                fermeture = (
                    "13:00" if jour.weekday() == 5
                    else "18:00"
                )

                if fin_examen.strftime(
                    "%H:%M"
                ) > fermeture:
                    continue

                moment = datetime.combine(
                    jour,
                    debut.time(),
                    tzinfo=TZ
                )

                if moment <= datetime.now(TZ):
                    continue

                candidats.append(
                    (
                        examen["exam_id"],
                        jour.isoformat(),
                        heure
                    )
                )

        jour += timedelta(days=1)

    return candidats


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    args = parser.parse_args()

    examens = charger_examens()
    candidats = generer_candidats(examens)

    with get_connection() as conn:
        verifier_configurations(conn, examens)

        rdvs_avant = conn.execute(
            "SELECT COUNT(*) FROM appointments"
        ).fetchone()[0]

        slots_avant = conn.execute(
            "SELECT COUNT(*) FROM slots"
        ).fetchone()[0]

        print("\n=== GENERATION CALENDRIER ===")
        print("Examens :", len(examens))
        print("Créneaux candidats :", len(candidats))
        print("Rendez-vous existants :", rdvs_avant)
        print("Créneaux existants :", slots_avant)

        if not args.apply:
            print("\nMODE PREVISUALISATION")
            print("Aucune modification SQLite.")
            return

        backup = sauvegarder(conn)
        print("Sauvegarde :", backup)

        ajoutes = 0

        try:
            conn.execute("BEGIN IMMEDIATE")

            for exam_id, date, heure in candidats:
                resultat = conn.execute(
                    """
                    INSERT INTO slots (
                        exam_id,
                        slot_date,
                        slot_time,
                        status
                    )
                    SELECT ?, ?, ?, 'AVAILABLE'
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM slots
                        WHERE exam_id = ?
                          AND slot_date = ?
                          AND slot_time = ?
                    )
                    """,
                    (
                        exam_id,
                        date,
                        heure,
                        exam_id,
                        date,
                        heure
                    )
                )

                ajoutes += resultat.rowcount

            rdvs_apres = conn.execute(
                "SELECT COUNT(*) FROM appointments"
            ).fetchone()[0]

            if rdvs_apres != rdvs_avant:
                raise RuntimeError(
                    "Les rendez-vous ont changé."
                )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        print("\nGENERATION TERMINEE")
        print("Nouveaux créneaux :", ajoutes)
        print("Rendez-vous conservés :", rdvs_apres)
        print(
            "Total créneaux :",
            slots_avant + ajoutes
        )

        print(
            "\nLes disponibilités effectives restent "
            "soumises au contrôle des ressources."
        )


if __name__ == "__main__":
    main()
