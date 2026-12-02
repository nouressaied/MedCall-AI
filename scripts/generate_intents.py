
import csv
import random
from pathlib import Path
from collections import Counter

random.seed(42)

OUTPUT = Path("data/intent_requests.csv")
OUTPUT.parent.mkdir(parents=True, exist_ok=True)

# Cinq examens fictifs utilisés pour varier les demandes
exams = [
    "a right knee MRI",
    "a brain MRI",
    "a chest X-ray",
    "an abdominal ultrasound",
    "a lumbar spine CT scan",
]

# 50 demandes d'informations générales
general_topics = [
    "your opening hours",
    "your address",
    "your phone number",
    "your parking facilities",
    "your accepted payment methods",
    "your reception hours",
    "your weekend opening hours",
    "your public holiday schedule",
    "your contact details",
    "your accessibility facilities",
]

general_templates = [
    "Can you tell me about {topic}?",
    "I'd like information about {topic}.",
    "Where can I find information about {topic}?",
    "Could you explain {topic}?",
    "I have a question about {topic}.",
]

# 50 demandes d'informations sur les examens
exam_templates = [
    "How should I prepare for {exam}?",
    "What happens during {exam}?",
    "How long does {exam} take?",
    "Is fasting necessary before {exam}?",
    "What documents do I need for {exam}?",
    "Can you explain the procedure for {exam}?",
    "Do I need a prescription for {exam}?",
    "When are the results of {exam} available?",
    "What should I know before {exam}?",
    "Are there any preparation instructions for {exam}?",
]

# 50 demandes de consultation des disponibilités
availability_templates = [
    "Are there any appointments available for {exam}?",
    "Do you have an available slot for {exam} tomorrow?",
    "What times are available for {exam}?",
    "Can I check availability for {exam}?",
    "Is there an opening for {exam} next week?",
    "When is the next available slot for {exam}?",
    "Could you show me the available times for {exam}?",
    "Do you have any free slots for {exam} on Friday?",
    "I'd like to know the availability for {exam}.",
    "Are there any morning slots for {exam}?",
]

# 50 demandes explicites de réservation
booking_templates = [
    "I'd like to book an appointment for {exam}.",
    "I want to schedule {exam}.",
    "Can you book me an appointment for {exam}?",
    "Please schedule an appointment for {exam}.",
    "I need to make a reservation for {exam}.",
    "I'd like to arrange an appointment for {exam}.",
    "Could you schedule {exam} for me?",
    "I want to reserve a slot for {exam}.",
    "Please help me book {exam}.",
    "I would like to make an appointment for {exam}.",
]

rows = []


def ajouter(texte, intention):
    rows.append({
        "text": texte.strip(),
        "intent": intention
    })


# GENERAL_INFO : 10 sujets x 5 formulations
for topic in general_topics:
    for template in general_templates:
        ajouter(
            template.format(topic=topic),
            "GENERAL_INFO"
        )

# EXAM_INFO : 10 formulations x 5 examens
for template in exam_templates:
    for exam in exams:
        ajouter(
            template.format(exam=exam),
            "EXAM_INFO"
        )

# CHECK_AVAILABILITY : 10 formulations x 5 examens
for template in availability_templates:
    for exam in exams:
        ajouter(
            template.format(exam=exam),
            "CHECK_AVAILABILITY"
        )

# BOOK_APPOINTMENT : 10 formulations x 5 examens
for template in booking_templates:
    for exam in exams:
        ajouter(
            template.format(exam=exam),
            "BOOK_APPOINTMENT"
        )

# Vérification des doublons
texts = [row["text"].lower() for row in rows]

assert len(rows) == 200, "Le dataset doit contenir 200 lignes."
assert len(texts) == len(set(texts)), "Doublons détectés."

random.shuffle(rows)

# Enregistrement CSV
with OUTPUT.open(
    "w",
    newline="",
    encoding="utf-8"
) as file:
    writer = csv.DictWriter(
        file,
        fieldnames=["text", "intent"]
    )
    writer.writeheader()
    writer.writerows(rows)

# Statistiques
counts = Counter(row["intent"] for row in rows)

print("\n=== DATASET MEDCALL-AI ===")
print("Fichier :", OUTPUT)
print("Nombre total :", len(rows))

for intent, count in sorted(counts.items()):
    print(f"{intent} : {count}")

print("\nExemples :")
for row in rows[:5]:
    print(f"[{row['intent']}] {row['text']}")

print("\nDataset généré avec succès.")
