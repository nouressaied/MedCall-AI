import csv
import json
import re
import unicodedata

from pathlib import Path

from src.frustration import WP5Detector

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

def load(path):
    with Path(path).open(
        encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))

def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(
        c for c in text
        if not unicodedata.combining(c)
    )
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())

datasets = {
    "LEGACY_TEST": load("data/frustration/test.csv"),
    "LEGACY_CHALLENGE": load("data/frustration/challenge_manual.csv"),
    "UNSEEN_TEST": load("data/frustration_v3/test_unseen.csv")
}

development = (
    load("data/frustration_v3/train.csv")
    + load("data/frustration_v3/val.csv")
)

dev_texts = {
    normalize(r["text"]) for r in development
}

unseen_texts = {
    normalize(r["text"])
    for r in datasets["UNSEEN_TEST"]
}

assert len(unseen_texts) == 40
assert not dev_texts.intersection(unseen_texts)

selected = json.loads(
    Path("results/wp5_v3/selected_candidate.json")
    .read_text(encoding="utf-8")
)

models = {
    "V2": Path("models/frustration"),
    "V3": (
        Path("models/frustration_v3")
        / selected["experiment"]
    )
}

summaries = []
details = []

def metrics(y, p):

    tn, fp, fn, tp = confusion_matrix(
        y, p, labels=[0, 1]
    ).ravel()

    return {
        "accuracy": float(accuracy_score(y, p)),
        "precision": float(
            precision_score(y, p, zero_division=0)
        ),
        "recall": float(
            recall_score(y, p, zero_division=0)
        ),
        "f1": float(
            f1_score(y, p, zero_division=0)
        ),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp)
    }

for version, folder in models.items():

    detector = WP5Detector(model_dir=folder)

    assert detector.neural is not None

    print("\n" + "=" * 60)
    print("MODELE :", version)
    print("ALPHA :", detector.alpha)
    print("THRESHOLD :", detector.threshold)

    for dataset, rows in datasets.items():

        y = []
        mlp = []
        hybrid = []

        for row in rows:

            result = detector.predict(row["text"])

            expected = int(row["label"])
            neural = int(result["neural_score"] >= 0.5)
            predicted = int(result["frustration_detected"])

            y.append(expected)
            mlp.append(neural)
            hybrid.append(predicted)

            details.append({
                "version": version,
                "dataset": dataset,
                "text": row["text"],
                "expected": expected,
                "mlp_prediction": neural,
                "hybrid_prediction": predicted,
                "neural_score": result["neural_score"],
                "lexical_score": result["lexical_score"],
                "final_score": result["frustration_score"]
            })

            if predicted != expected:
                print(
                    "ERREUR", dataset,
                    "| Attendu :", expected,
                    "| Predit :", predicted,
                    "| Texte :", row["text"]
                )

        for method, predictions in [
            ("MLP", mlp),
            ("HYBRID", hybrid)
        ]:

            result = {
                "version": version,
                "dataset": dataset,
                "method": method,
                "n": len(rows),
                **metrics(y, predictions)
            }

            summaries.append(result)

print("\n========== COMPARAISON FINALE ==========")

for s in summaries:

    print(
        s["version"],
        "|", s["dataset"],
        "|", s["method"],
        "| Acc :", round(s["accuracy"], 4),
        "| P :", round(s["precision"], 4),
        "| R :", round(s["recall"], 4),
        "| F1 :", round(s["f1"], 4),
        "| FP :", s["fp"],
        "| FN :", s["fn"]
    )

out = Path("results/wp5_v3")

(out / "final_comparison.json").write_text(
    json.dumps(summaries, indent=2),
    encoding="utf-8"
)

with (out / "final_predictions.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as f:
    writer = csv.DictWriter(
        f, fieldnames=list(details[0])
    )
    writer.writeheader()
    writer.writerows(details)

print("\nCOMPARAISON TERMINEE.")
