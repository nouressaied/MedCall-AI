
import csv
import random
from pathlib import Path
from collections import Counter

SOURCE = Path("data/intent_requests.csv")
OUTPUT = Path("data/intent_requests_v2.csv")

extra = {
    "GENERAL_INFO": [
        "Where are you guys located?",
        "Is your center open on Sundays?",
        "Can I pay by credit card?",
        "Is there parking nearby?",
        "Are you open during lunch?",
        "How can I contact reception?",
        "Do you accept walk-in visitors?",
        "What's the address of the clinic?",
        "Is the building wheelchair accessible?",
        "What time do you close tonight?",
    ],

    "EXAM_INFO": [
        "What should I do before my scan?",
        "Do I need to fast before the examination?",
        "Could you explain what happens during an MRI?",
        "Is there anything I should bring for my CT scan?",
        "How long will the ultrasound procedure take?",
        "What is the preparation for a brain MRI?",
        "Do I have to remove jewelry before my scan?",
        "When can I collect my X-ray results?",
        "Could you walk me through the examination?",
        "What documents are required for a scan?",
    ],

    "CHECK_AVAILABILITY": [
        "Do you have anything free tomorrow afternoon?",
        "Any openings for an MRI this Friday?",
        "Is there a chance of getting a slot next week?",
        "What's the earliest time you have available?",
        "Do you have room for a CT scan tomorrow?",
        "Are there any cancellations today?",
        "Could you tell me which slots are still free?",
        "I just want to see the available appointments.",
        "Is there any availability in the morning?",
        "Which days can I come in for an ultrasound?",
    ],

    "BOOK_APPOINTMENT": [
        "Could you please put me down for an ultrasound?",
        "I'd like to come in for a scan next Monday.",
        "Sign me up for a knee MRI, please.",
        "Can you fit me in for an X-ray?",
        "I need to get my CT scan scheduled.",
        "Please reserve the next available appointment.",
        "I'd like you to arrange my examination.",
        "Can we go ahead and book the MRI?",
        "Please make a booking for tomorrow.",
        "I want to confirm an appointment for Friday.",
    ]
}

with SOURCE.open("r", encoding="utf-8") as file:
    rows = list(csv.DictReader(file))

existing = {row["text"].strip().lower() for row in rows}

for intent, phrases in extra.items():
    for phrase in phrases:
        if phrase.strip().lower() not in existing:
            rows.append({
                "text": phrase,
                "intent": intent
            })
            existing.add(phrase.strip().lower())

random.Random(42).shuffle(rows)

with OUTPUT.open("w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(
        file,
        fieldnames=["text", "intent"]
    )
    writer.writeheader()
    writer.writerows(rows)

print("\n=== DATASET V2 ===")
print("Total :", len(rows))

for intent, count in sorted(
    Counter(row["intent"] for row in rows).items()
):
    print(f"{intent} : {count}")

print("\nFichier créé :", OUTPUT)
