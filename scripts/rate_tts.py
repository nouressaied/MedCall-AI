
import csv
import random
import winsound
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/audio_benchmark/tts"

RATINGS = OUT / "tts_ratings.csv"

FIELDS = [
    "listener_id",
    "audio_id",
    "naturalite",
    "intelligibilite",
    "prononciation",
    "commentaire"
]


def read_note(label):

    while True:

        value = input(label + " (1-5) : ").strip()

        if value in {"1", "2", "3", "4", "5"}:
            return value

        print("Veuillez entrer une note de 1 a 5.")


def save(rows):

    temporary = RATINGS.with_suffix(".tmp")

    with temporary.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=FIELDS
        )

        writer.writeheader()
        writer.writerows(rows)

    temporary.replace(RATINGS)


def main():

    with RATINGS.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:
        rows = list(csv.DictReader(f))

    expected = {
        (f"L{i:02}", f"T{j:02}")
        for i in range(1, 6)
        for j in range(1, 11)
    }

    keys = {
        (r["listener_id"], r["audio_id"])
        for r in rows
    }

    assert len(rows) == 50 and keys == expected

    print("=== MEDCALL-AI : EVALUATION TTS ===")
    print("1 : Tres mauvais")
    print("2 : Mauvais")
    print("3 : Acceptable")
    print("4 : Bon")
    print("5 : Excellent")

    listener = input(
        "\nIdentifiant auditeur L01-L05 : "
    ).strip().upper()

    if listener not in {
        f"L{i:02}" for i in range(1, 6)
    }:
        raise SystemExit("Identifiant invalide.")

    selected = [
        r for r in rows
        if r["listener_id"] == listener
    ]

    pending = [
        r for r in selected
        if not all(
            r[k] in {"1", "2", "3", "4", "5"}
            for k in FIELDS[2:5]
        )
    ]

    if not pending:
        print("Cet auditeur a deja termine.")
        return

    # Randomisation de l'ordre d'ecoute.
    random.Random(listener).shuffle(pending)

    for i, row in enumerate(pending, 1):

        aid = row["audio_id"]
        audio = OUT / f"{aid}.wav"

        if not audio.is_file():
            raise FileNotFoundError(audio)

        print(f"\n=== AUDIO {i}/{len(pending)} ===")

        input("Entree pour ecouter...")

        winsound.PlaySound(
            str(audio),
            winsound.SND_FILENAME
        )

        while input(
            "Reecouter ? (o/n) : "
        ).strip().lower() == "o":

            winsound.PlaySound(
                str(audio),
                winsound.SND_FILENAME
            )

        row["naturalite"] = read_note(
            "Naturalite de la voix"
        )

        row["intelligibilite"] = read_note(
            "Facilite de comprehension"
        )

        row["prononciation"] = read_note(
            "Qualite de prononciation"
        )

        row["commentaire"] = input(
            "Commentaire facultatif : "
        ).strip()

        save(rows)

        print("Evaluation enregistree.")

    print("\nMerci pour votre participation.")
    print("Auditeur :", listener)
    print("Evaluation terminee.")


if __name__ == "__main__":
    main()
