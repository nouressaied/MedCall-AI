
import csv
from pathlib import Path
from collections import Counter

SOURCE = Path("data/configuration_examens_a_valider.csv")
DESTINATION = Path("data/configuration_examens_prepares.csv")

DUREES_DEMO = {
    "IRM": 30,
    "SCANNER": 20,
    "RADIOGRAPHIE": 15,
    "ECHOGRAPHIE": 20,
}

def main():
    with SOURCE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        examens = list(csv.DictReader(fichier))

    configurations = []
    en_attente = []

    for examen in examens:
        if examen["commentaire"] != "CONFIGURATION STANDARD A VALIDER":
            en_attente.append(examen)
            continue

        modalite = examen["modalite"].upper()

        if modalite not in DUREES_DEMO:
            raise ValueError(
                f"Modalité inconnue : {modalite}"
            )

        configuration = {
            "exam_id": examen["exam_id"],
            "nom_examen": examen["nom_examen"],
            "modalite": modalite,
            "required_equipment_modality": modalite,
            "required_room_type": modalite,
            "duration_minutes": DUREES_DEMO[modalite],
            "requires_doctor": "",
            "validation": "A_VALIDER",
            "commentaire": (
                "Configuration de simulation. "
                "Besoin en médecin à confirmer."
            ),
        }

        configurations.append(configuration)

    if len(configurations) != 102 or len(en_attente) != 26:
        raise ValueError(
            "Répartition inattendue : "
            f"{len(configurations)} standards, "
            f"{len(en_attente)} particuliers."
        )

    champs = list(configurations[0].keys())

    with DESTINATION.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        writer = csv.DictWriter(
            fichier,
            fieldnames=champs
        )
        writer.writeheader()
        writer.writerows(configurations)

    print("\n=== CONFIGURATIONS PREPAREES ===")
    print("Standards :", len(configurations))
    print("Protocoles en attente :", len(en_attente))
    print("Fichier :", DESTINATION)

    print("\nRepartition :")
    for modalite, nombre in Counter(
        e["modalite"] for e in configurations
    ).items():
        print(modalite, ":", nombre)

    print("\nAUCUNE MODIFICATION DE SQLITE")
    print("Les configurations restent a valider.")

if __name__ == "__main__":
    main()
