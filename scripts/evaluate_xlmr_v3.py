
import csv
import json
import time
import re
import unicodedata

from pathlib import Path
from collections import Counter

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report,
    confusion_matrix
)

from src.qualification.intent_classifier import (
    classifier_intention,
    charger_classifieur,
    MODEL_DIR
)

ROOT = Path(__file__).resolve().parents[1]

OUT = ROOT / "results/wp3"

LABELS = [
    "GENERAL_INFO",
    "EXAM_INFO",
    "CHECK_AVAILABILITY",
    "BOOK_APPOINTMENT"
]

def load(path):

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:

        return list(csv.DictReader(f))


def normalize(text):

    text = unicodedata.normalize("NFKC", text)
    text = text.casefold()
    text = re.sub(r"[^\w\s]", " ", text)

    return " ".join(text.split())


def main():

    train = load(
        ROOT / "data/intents_v3/train.csv"
    )

    validation = load(
        ROOT / "data/intents_v3/validation.csv"
    )

    test = load(
        ROOT / "data/intents_v2/test_independent.csv"
    )

    seen = {
        normalize(r["text"])
        for r in train + validation
    }

    filtered = []
    excluded = []
    used = {}

    for row in test:

        key = normalize(row["text"])

        assert row["intent"] in LABELS
        assert key

        if key in seen:
            excluded.append({
                **row,
                "reason": "TRAIN_OR_VALIDATION_OVERLAP"
            })
            continue

        if key in used:

            if used[key] != row["intent"]:
                raise ValueError(
                    "Conflicting annotations: " + key
                )

            excluded.append({
                **row,
                "reason": "DUPLICATE_TEST"
            })
            continue

        used[key] = row["intent"]
        filtered.append(row)

    print("Model :", MODEL_DIR)
    print("Train :", len(train))
    print("Validation :", len(validation))
    print("Test initial :", len(test))
    print("Excluded :", len(excluded))
    print("Test final :", len(filtered))

    support = Counter(
        r["intent"] for r in filtered
    )

    print("Classes :", dict(support))

    assert set(support) == set(LABELS), (
        "Une ou plusieurs classes manquent."
    )

    # Model loading outside inference measurement.

    start = time.perf_counter()

    tokenizer, model = charger_classifieur()

    loading_time = time.perf_counter() - start

    assert set(
        model.config.id2label.values()
    ) == set(LABELS)

    classifier_intention(
        "What are your opening hours?"
    )

    results = []

    for i, row in enumerate(filtered, 1):

        start = time.perf_counter()

        prediction = classifier_intention(
            row["text"]
        )

        elapsed = time.perf_counter() - start

        expected = row["intent"]
        predicted = prediction["intent"]

        assert predicted in LABELS

        result = {
            "id": i,
            "text": row["text"],
            "expected": expected,
            "predicted": predicted,
            "confidence": prediction["score"],
            "correct": expected == predicted,
            "latency_seconds": round(elapsed, 6)
        }

        results.append(result)

        print(
            f"[{i}/{len(filtered)}]",
            "PASS" if result["correct"] else "FAIL",
            "|", expected,
            "->", predicted,
            "|", row["text"],
            flush=True
        )

    y_true = [
        r["expected"] for r in results
    ]

    y_pred = [
        r["predicted"] for r in results
    ]

    report = {
        "model": MODEL_DIR.name,
        "dataset": "data/intents_v2/test_independent.csv",
        "evaluation_type": "NEURAL_CLASSIFIER_ONLY",
        "train_size": len(train),
        "validation_size": len(validation),
        "initial_test_size": len(test),
        "excluded_examples": excluded,
        "test_size": len(results),
        "class_distribution": dict(support),
        "correct": sum(r["correct"] for r in results),
        "accuracy": accuracy_score(y_true, y_pred),
        "precision_macro": precision_score(
            y_true, y_pred,
            labels=LABELS,
            average="macro",
            zero_division=0
        ),
        "recall_macro": recall_score(
            y_true, y_pred,
            labels=LABELS,
            average="macro",
            zero_division=0
        ),
        "f1_macro": f1_score(
            y_true, y_pred,
            labels=LABELS,
            average="macro",
            zero_division=0
        ),
        "classification_report": classification_report(
            y_true, y_pred,
            labels=LABELS,
            output_dict=True,
            zero_division=0
        ),
        "labels": LABELS,
        "confusion_matrix": confusion_matrix(
            y_true, y_pred,
            labels=LABELS
        ).tolist(),
        "model_loading_seconds": round(
            loading_time, 4
        ),
        "mean_inference_seconds": round(
            sum(
                r["latency_seconds"]
                for r in results
            ) / len(results),
            6
        ),
        "errors": [
            r for r in results
            if not r["correct"]
        ],
        "limitations": (
            "Normalized exact overlap removed. "
            "Semantic overlap and prior development "
            "exposure are not excluded."
        )
    }

    OUT.mkdir(parents=True, exist_ok=True)

    with (OUT / "xlmr_v3_predictions.csv").open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(results[0])
        )

        writer.writeheader()
        writer.writerows(results)

    (OUT / "xlmr_v3_evaluation.json").write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n=== XLM-R V3 RESULTS ===")
    print(json.dumps(report, indent=2))

    print("\nNo training.")
    print("No SQLite modification.")
    print("No Ollama calls.")


if __name__ == "__main__":
    main()
