
import csv
from pathlib import Path
from collections import Counter

from sklearn.model_selection import train_test_split

SOURCE = Path("data/intent_requests_v2.csv")
OUTPUT = Path("data/intents_v2")

OUTPUT.mkdir(parents=True, exist_ok=True)

with SOURCE.open("r", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

assert len(rows) == 240, "Le dataset doit contenir 240 phrases."

train, temp = train_test_split(
    rows,
    test_size=0.30,
    random_state=42,
    stratify=[row["intent"] for row in rows]
)

validation, test = train_test_split(
    temp,
    test_size=0.50,
    random_state=42,
    stratify=[row["intent"] for row in temp]
)


def sauvegarder(nom, donnees):
    chemin = OUTPUT / nom

    with chemin.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["text", "intent"]
        )

        writer.writeheader()
        writer.writerows(donnees)

    print(f"\n{nom} : {len(donnees)} phrases")

    comptes = Counter(row["intent"] for row in donnees)

    for intention, nombre in sorted(comptes.items()):
        print(f"  {intention}: {nombre}")


sauvegarder("train.csv", train)
sauvegarder("validation.csv", validation)
sauvegarder("test.csv", test)

print("\nPréparation V2 terminée.")
