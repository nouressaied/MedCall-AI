
import argparse
import csv
import sqlite3
from datetime import datetime
from pathlib import Path

from src.storage.database import get_connection


SOURCE = Path("data/configuration_examens_validation_demo.csv")
BACKUP_DIR = Path("data/database/backups")

DUREES_DEMO = {
    "IRM": 30,
    "SCANNER": 20,
    "RADIOGRAPHIE": 15,
    "ECHOGRAPHIE": 20,
}


def charger_configurations():
    with SOURCE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        configurations = list(csv.DictReader(fichier))

    ids = [c["exam_id"] for c in configurations]

    if len(configurations) != 102 or len(set(ids)) != 102:
        raise ValueError(
            "Le fichier doit contenir 102 examens distincts."
        )

    for config in configurations:
        modalite = config["modalite"].upper()

        if config["validation"] != "PROPOSITION_DEMO":
            raise ValueError(
                f"Statut inattendu : {config['exam_id']}"
            )

        if modalite not in DUREES_DEMO:
            raise ValueError(
                f"Modalité inconnue : {config['exam_id']}"
            )

        if config["required_equipment_modality"] != modalite:
            raise ValueError(
                f"Équipement incohérent : {config['exam_id']}"
            )

        if config["required_room_type"] != modalite:
            raise ValueError(
                f"Salle incohérente : {config['exam_id']}"
            )

        if int(config["duration_minutes"]) != DUREES_DEMO[modalite]:
            raise ValueError(
                f"Durée inattendue : {config['exam_id']}"
            )

        if config["requires_doctor"] != "0":
            raise ValueError(
                f"Besoin en médecin inattendu : {config['exam_id']}"
            )

    return configurations


def sauvegarder(conn):
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    nom = (
        "medcall_avant_activation_"
        + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        + ".db"
    )

    chemin = BACKUP_DIR / nom

    with sqlite3.connect(str(chemin)) as sauvegarde:
        conn.backup(sauvegarde)

    return chemin


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Appliquer les configurations dans SQLite"
    )

    parser.add_argument(
        "--approve-demo-rules",
        action="store_true",
        help="Approuver explicitement les règles de simulation"
    )

    args = parser.parse_args()

    if args.apply and not args.approve_demo_rules:
        parser.error(
            "--apply exige aussi --approve-demo-rules"
        )

    configurations = charger_configurations()

    with get_connection() as conn:
        # Vérifier que les 102 examens existent déjà.
        for config in configurations:
            ligne = conn.execute(
                """
                SELECT exam_id,
                       required_equipment_modality,
                       required_room_type
                FROM exam_requirements
                WHERE exam_id = ?
                """,
                (config["exam_id"],)
            ).fetchone()

            if ligne is None:
                raise ValueError(
                    f"Examen absent de SQLite : {config['exam_id']}"
                )

            # Ne jamais écraser une configuration existante.
            if (
                ligne["required_equipment_modality"] is not None
                or ligne["required_room_type"] is not None
            ):
                raise ValueError(
                    f"Examen déjà configuré : {config['exam_id']}"
                )

        rdv_avant = conn.execute(
            "SELECT COUNT(*) FROM appointments"
        ).fetchone()[0]

        print("\n=== ACTIVATION EXAMENS MEDCALL-AI ===")
        print("Configurations à intégrer :", len(configurations))
        print("Rendez-vous existants :", rdv_avant)

        if not args.apply:
            print("\nMODE SIMULATION / PREVISUALISATION")
            print("Aucune modification SQLite.")
            print("Exécuter avec les options d'approbation")
            print("uniquement après validation des règles.")
            return

        # Sauvegarde AVANT toute modification.
        sauvegarde = sauvegarder(conn)
        print("Sauvegarde :", sauvegarde)

        try:
            conn.execute("BEGIN IMMEDIATE")

            for config in configurations:
                conn.execute(
                    """
                    UPDATE exam_requirements
                    SET duration_minutes = ?,
                        required_equipment_modality = ?,
                        required_room_type = ?,
                        requires_doctor = ?
                    WHERE exam_id = ?
                      AND required_equipment_modality IS NULL
                      AND required_room_type IS NULL
                    """,
                    (
                        int(config["duration_minutes"]),
                        config["required_equipment_modality"],
                        config["required_room_type"],
                        int(config["requires_doctor"]),
                        config["exam_id"]
                    )
                )

            rdv_apres = conn.execute(
                "SELECT COUNT(*) FROM appointments"
            ).fetchone()[0]

            if rdv_avant != rdv_apres:
                raise RuntimeError(
                    "Le nombre de rendez-vous a changé."
                )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        print("\nCONFIGURATIONS ACTIVEES")
        print("Examens ajoutés :", len(configurations))
        print("Rendez-vous conservés :", rdv_apres)
        print("Créneaux créés : 0")
        print("Prochaine étape : génération du calendrier.")


if __name__ == "__main__":
    main()
