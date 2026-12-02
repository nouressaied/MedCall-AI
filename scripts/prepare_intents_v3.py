
"""Préparation d'un jeu d'entraînement V3 enrichi pour MedCall-AI.

Conserve la V2, ajoute des formulations contrastives équilibrées,
et interdit les doublons exacts avec les jeux d'évaluation V2.
"""

import csv
import random
from collections import Counter
from pathlib import Path

SOURCE = Path("data/intents_v2")
DESTINATION = Path("data/intents_v3")

SEED = 42

NOUVEAUX_EXEMPLES = {
    "GENERAL_INFO": [
        "Do you have a lift for visitors who cannot use stairs?",
        "Could my family wait inside while I am being examined?",
        "Will the front desk be staffed during the midday break?",
        "How do visitors enter the building after arriving?",
        "Can I use my bank card at the reception counter?",
        "Who should I call for an administrative enquiry?",
        "Where should I go to collect a payment receipt?",
        "Is the clinic entrance suitable for people in wheelchairs?",
        "Does your office remain open throughout lunchtime?",
        "Could you tell me where the visitor parking entrance is?",
        "How late can I speak with someone at reception?",
        "Can patients request a copy of their billing documents?",
    ],
    "EXAM_INFO": [
        "What does the patient experience inside the scanner?",
        "Could you describe the steps of a knee MRI?",
        "Is it necessary to stay motionless during imaging?",
        "What kind of preparation is involved in ultrasound?",
        "Why might a scan require an injection beforehand?",
        "How does magnetic resonance imaging work?",
        "Could you describe the procedure for a chest radiograph?",
        "Should I mention implanted medical devices before an MRI?",
        "What is the purpose of contrast during imaging?",
        "What happens immediately before a CT examination?",
        "Can you explain the differences between MRI and ultrasound?",
        "What should I expect during a spinal examination?",
    ],
    "CHECK_AVAILABILITY": [
        "Could you see whether the scanner has free time on Thursday?",
        "I only want to check if an imaging slot is vacant.",
        "Is the MRI timetable fully occupied tomorrow morning?",
        "Which dates are still open for a radiology visit?",
        "Could you inspect the schedule without booking anything?",
        "Are there unused examination times later this afternoon?",
        "Does the ultrasound calendar show any free openings?",
        "I need to know when the next scan slot becomes free.",
        "Can you check whether Friday morning is already full?",
        "Is a radiograph time still vacant around eleven?",
        "Please tell me which examination hours remain unreserved.",
        "Could you look for available times without confirming a visit?",
    ],
    "BOOK_APPOINTMENT": [
        "Please put my examination into your booking system.",
        "I'd like you to register a visit for my knee scan.",
        "Can we finalize an appointment for next Thursday?",
        "I want to secure the morning slot for my radiograph.",
        "Please create a booking for my imaging procedure.",
        "Could you add my ultrasound visit to the schedule?",
        "I have decided to reserve an examination time.",
        "Go ahead and register my appointment for Friday.",
        "Can you officially schedule my medical imaging visit?",
        "I'd like to finalize a reservation under my name.",
        "Please save an appointment for my upcoming scan.",
        "I want to arrange a confirmed radiology appointment.",
    ],
}


def lire_csv(chemin):
    with chemin.open(
        "r", encoding="utf-8-sig", newline=""
    ) as fichier:
        return list(csv.DictReader(fichier))


def normaliser(texte):
    return " ".join(texte.casefold().split())


def ecrire_csv(chemin, lignes):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open(
        "w", encoding="utf-8", newline=""
    ) as fichier:
        writer = csv.DictWriter(
            fichier, fieldnames=["text", "intent"]
        )
        writer.writeheader()
        writer.writerows(lignes)


def main():
    train = lire_csv(SOURCE / "train.csv")
    validation = lire_csv(SOURCE / "validation.csv")

    jeux_evaluation = [
        SOURCE / "validation.csv",
        SOURCE / "test.csv",
        SOURCE / "test_independent.csv",
    ]

    textes_reserves = set()

    for chemin in jeux_evaluation:
        for ligne in lire_csv(chemin):
            textes_reserves.add(
                normaliser(ligne["text"])
            )

    lignes = [
        {
            "text": ligne["text"],
            "intent": ligne["intent"]
        }
        for ligne in train
    ]

    for intention, phrases in NOUVEAUX_EXEMPLES.items():
        for phrase in phrases:
            lignes.append({
                "text": phrase,
                "intent": intention
            })

    # Contrôle de tous les doublons exacts.
    textes = [normaliser(ligne["text"]) for ligne in lignes]

    if len(textes) != len(set(textes)):
        raise ValueError(
            "Doublons détectés dans l'entraînement V3."
        )

    conflits = set(textes) & textes_reserves

    if conflits:
        raise ValueError(
            "Chevauchement exact avec les données "
            f"d'évaluation : {sorted(conflits)}"
        )

    random.Random(SEED).shuffle(lignes)

    # Contrôler le résultat avant toute écriture.
    compteurs = Counter(
        ligne["intent"] for ligne in lignes
    )

    if len(set(compteurs.values())) != 1:
        raise ValueError(
            "Les quatre classes ne sont pas équilibrées."
        )

    ecrire_csv(
        DESTINATION / "train.csv",
        lignes
    )

    # Validation V2 conservée pour comparer les checkpoints,
    # sans l'utiliser dans l'entraînement.
    ecrire_csv(
        DESTINATION / "validation.csv",
        [
            {
                "text": ligne["text"],
                "intent": ligne["intent"]
            }
            for ligne in validation
        ]
    )

    print("\n=== DATASET MEDCALL-AI V3 ===")
    print("Total entraînement :", len(lignes))
    print("Total validation :", len(validation))

    for intention, nombre in sorted(compteurs.items()):
        print(f"{intention}: {nombre}")

    print("\nDoublons exacts internes : 0")
    print("Chevauchement exact avec évaluations V2 : 0")
    print("V2 conservée intacte.")
    print("Préparation V3 terminée.")


if __name__ == "__main__":
    main()
