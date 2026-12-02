
"""Configuration DEMO des ressources pour les 92 examens MedCall-AI.

- Lit le catalogue CSV.
- Ajoute l'appareil et la salle d'échographie manquants.
- Configure les examens non encore configurés.
- Préserve EX001, EX002 et toutes les configurations existantes.
- Ne modifie ni slots ni appointments.
"""
import csv
from collections import Counter
from pathlib import Path

from src.storage.database import get_connection, initialiser_database

BASE_DIR = Path(__file__).resolve().parents[2]
CATALOGUE = BASE_DIR / "data" / "catalogue_examens.csv"

# Hypothèses pour la DEMONSTRATION uniquement.
# Les durées devront être confirmées par le centre médical.
CONFIG = {
    "IRM": {
        "modalite": "IRM",
        "duree": 30,
        "salle": "IRM",
        "medecin": 0,
    },
    "RADIOGRAPHIE": {
        "modalite": "RADIOGRAPHIE",
        "duree": 15,
        "salle": "RADIOGRAPHIE",
        "medecin": 0,
    },
    "ÉCHOGRAPHIE": {
        "modalite": "ECHOGRAPHIE",
        "duree": 20,
        "salle": "ECHOGRAPHIE",
        "medecin": 0,
    },
    "SCANNER": {
        "modalite": "SCANNER",
        "duree": 20,
        "salle": "SCANNER",
        "medecin": 0,
    },
}


def normaliser_modalite(texte):
    return (texte or "").strip().upper()


def lire_catalogue():
    if not CATALOGUE.is_file():
        raise FileNotFoundError(
            f"Catalogue introuvable : {CATALOGUE}"
        )

    with CATALOGUE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as fichier:
        lecteur = csv.DictReader(fichier)
        colonnes = set(lecteur.fieldnames or [])

        if not {"exam_id", "modalite"} <= colonnes:
            raise ValueError(
                "Le CSV doit contenir exam_id et modalite."
            )

        examens = []
        identifiants = set()

        for ligne in lecteur:
            exam_id = (ligne.get("exam_id") or "").strip()
            modalite = normaliser_modalite(
                ligne.get("modalite")
            )

            if not exam_id:
                raise ValueError("exam_id vide dans le CSV.")

            if exam_id in identifiants:
                raise ValueError(
                    f"Examen dupliqué : {exam_id}"
                )

            if modalite not in CONFIG:
                raise ValueError(
                    f"Modalité inconnue pour {exam_id}: "
                    f"{modalite}"
                )

            identifiants.add(exam_id)
            examens.append((exam_id, modalite))

    return examens


def configurer():
    initialiser_database()
    examens = lire_catalogue()

    if not examens:
        raise ValueError("Le catalogue est vide.")

    compteurs = Counter(modalite for _, modalite in examens)

    print("=== CATALOGUE MEDCALL-AI ===")
    for modalite, nombre in sorted(compteurs.items()):
        print(f"{modalite}: {nombre}")
    print(f"TOTAL: {len(examens)}")

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        # Ressources DEMO pour l'échographie.
        conn.execute(
            """INSERT OR IGNORE INTO equipment
               (name, modality, active)
               VALUES (?, ?, 1)""",
            ("ECHOGRAPHIE-01-DEMO", "ECHOGRAPHIE"),
        )

        conn.execute(
            """INSERT OR IGNORE INTO rooms
               (name, room_type, active)
               VALUES (?, ?, 1)""",
            ("Salle échographie 1 (DEMO)", "ECHOGRAPHIE"),
        )

        nouveaux = 0
        existants = 0

        for exam_id, modalite in examens:
            config = CONFIG[modalite]

            # Ne jamais écraser une configuration existante.
            curseur = conn.execute(
                """INSERT OR IGNORE INTO exam_requirements (
                    exam_id,
                    duration_minutes,
                    modality,
                    required_equipment_modality,
                    required_room_type,
                    requires_doctor
                )
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    exam_id,
                    config["duree"],
                    config["modalite"],
                    config["modalite"],
                    config["salle"],
                    config["medecin"],
                ),
            )

            if curseur.rowcount == 1:
                nouveaux += 1
            else:
                existants += 1

        conn.commit()

        print("\n=== CONFIGURATION ===")
        print("Nouveaux examens configurés :", nouveaux)
        print("Configurations conservées :", existants)

        print("\n=== RESSOURCES ===")
        for table in (
            "exam_requirements",
            "equipment",
            "rooms",
            "doctors",
            "appointments",
        ):
            nombre = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            print(f"{table}: {nombre}")

        print("\n=== CONTROLE ===")

        manquants = conn.execute(
            """SELECT er.exam_id
               FROM exam_requirements er
               WHERE NOT EXISTS (
                   SELECT 1 FROM equipment e
                   WHERE e.modality =
                         er.required_equipment_modality
                     AND e.active = 1
               )
               OR NOT EXISTS (
                   SELECT 1 FROM rooms r
                   WHERE r.room_type =
                         er.required_room_type
                     AND r.active = 1
               )"""
        ).fetchall()

        if manquants:
            print(
                "Examens sans ressources compatibles :",
                [r[0] for r in manquants],
            )
        else:
            print("Toutes les modalités ont des ressources DEMO.")

        print("\nConfiguration terminée.")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    configurer()
