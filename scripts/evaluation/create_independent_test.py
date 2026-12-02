
import csv
from pathlib import Path

DATA = {
    "GENERAL_INFO": [
        "Does the reception desk close for lunch?",
        "Is the imaging center accessible by wheelchair?",
        "Where can I park my car near the clinic?",
        "Can someone accompany me to the center?",
        "Is the reception open on national holidays?",
        "Which payment methods does your center accept?",
        "Can I settle the bill using cash?",
        "Do you provide invoices for insurance claims?",
        "Is there a waiting area for accompanying relatives?",
        "How can I reach the reception by telephone?",
        "Does the building have an elevator?",
        "Where exactly is the medical imaging center located?",
        "Can I receive my invoice by email?",
        "Is there a separate entrance for disabled visitors?",
        "What is the postal address of the center?",
        "Is the reception desk staffed on Saturday mornings?",
        "Do you accept private health insurance?",
        "Are patients required to bring identification?",
        "What time does the front desk close on weekdays?",
        "Is there a contact number for administrative questions?"
    ],

    "EXAM_INFO": [
        "Will I need to hold my breath during a CT scan?",
        "What happens during a knee ultrasound examination?",
        "Does an MRI examination make loud noises?",
        "Can I wear metal accessories during an MRI?",
        "What preparation is usually needed for abdominal imaging?",
        "What is the difference between a CT scan and an MRI?",
        "Will I need to change into a medical gown?",
        "How is a standard chest radiograph performed?",
        "Can an ultrasound examination cause discomfort?",
        "What should I expect inside an MRI machine?",
        "Why might a doctor request contrast material?",
        "Are there preparation instructions for pelvic ultrasound?",
        "Will I have to remain still during my scan?",
        "What information does a shoulder MRI provide?",
        "What is the purpose of an abdominal radiograph?",
        "Is an examination possible with a metallic implant?",
        "How does Doppler ultrasound differ from regular ultrasound?",
        "What is involved in a cervical spine scan?",
        "Why are some imaging examinations performed with contrast?",
        "What should a patient know before an ankle MRI?"
    ],

    "CHECK_AVAILABILITY": [
        "Is there an empty MRI slot early next Tuesday?",
        "Which afternoon has room for a shoulder scan?",
        "Could you check if any ultrasound slots remain this week?",
        "Do you have an opening for a CT examination after noon?",
        "Is the radiology schedule full on Friday?",
        "What is the earliest free appointment time for imaging?",
        "Are any knee MRI times unoccupied tomorrow?",
        "Can you look up the remaining scan slots for Monday?",
        "Is there a free examination slot before the weekend?",
        "Which days still have ultrasound availability?",
        "Do you have any free radiography times in the evening?",
        "Could you verify the schedule for abdominal imaging?",
        "Are there open CT slots during the second week of December?",
        "What available time windows do you have for pelvic imaging?",
        "Is the MRI calendar already booked out for Wednesday?",
        "Can you tell me whether 10 AM is still free?",
        "What is the next open slot for a chest X-ray?",
        "Would an ankle MRI slot be available after 3 PM?",
        "Are morning imaging times still available this month?",
        "Could you check tomorrow's examination schedule for free times?"
    ],

    "BOOK_APPOINTMENT": [
        "Please reserve the earliest free slot for my MRI.",
        "I want you to schedule my ankle radiograph.",
        "Go ahead and arrange my ultrasound visit.",
        "Could you put me on the calendar for a CT examination?",
        "I would like to secure a slot for pelvic imaging.",
        "Please register an appointment for my shoulder scan.",
        "Set up a radiography visit for next Thursday.",
        "I need you to schedule my examination for the afternoon.",
        "Could you reserve a morning imaging appointment for me?",
        "Please help me fix a date for my abdominal ultrasound.",
        "I want to confirm a booking for a knee MRI.",
        "Arrange my scan appointment for the end of the week.",
        "Can you schedule an examination under my name?",
        "I would like to book the next available radiology visit.",
        "Please add a chest X-ray appointment to the calendar.",
        "I am ready to make a reservation for an ultrasound.",
        "Could you help me secure an imaging visit on Friday?",
        "I need an appointment scheduled for my lumbar scan.",
        "Please book an examination slot for the coming Monday.",
        "I would like you to arrange my imaging appointment now."
    ]
}

OUTPUT = Path("data/intents_v2/test_independent.csv")
TRAIN = Path("data/intents_v2/train.csv")
OLD_TEST = Path("data/intents_v2/test.csv")


def lire_textes(chemin):
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        return {
            " ".join(row["text"].casefold().split())
            for row in csv.DictReader(f)
        }


def main():
    lignes = [
        {"text": phrase, "intent": intention}
        for intention, phrases in DATA.items()
        for phrase in phrases
    ]

    if len(lignes) != 80:
        raise ValueError("Le jeu doit contenir 80 phrases.")

    textes_existants = (
        lire_textes(TRAIN) | lire_textes(OLD_TEST)
    )

    doublons = [
        ligne["text"]
        for ligne in lignes
        if " ".join(ligne["text"].casefold().split())
        in textes_existants
    ]

    if doublons:
        print("Attention : doublons avec les anciens jeux :")
        for phrase in doublons:
            print("-", phrase)
        raise ValueError(
            "Corrigez les doublons avant l'enregistrement."
        )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open(
        "w", encoding="utf-8", newline=""
    ) as fichier:
        writer = csv.DictWriter(
            fichier, fieldnames=["text", "intent"]
        )
        writer.writeheader()
        writer.writerows(lignes)

    print("=== NOUVEAU JEU DE TEST ===")
    print("Fichier :", OUTPUT)
    print("Nombre total :", len(lignes))

    for intention, phrases in DATA.items():
        print(intention, ":", len(phrases))

    print("Aucun doublon exact avec les anciens jeux.")


if __name__ == "__main__":
    main()
