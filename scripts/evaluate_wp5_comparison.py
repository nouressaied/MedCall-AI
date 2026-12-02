
import csv
import json
import time
import unicodedata
import re

from pathlib import Path

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

from src.frustration.hybrid_detector import WP5Detector
from src.frustration.lexical_detector import lexical_signals

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/frustration"
OUT = ROOT / "results/wp5"

CONFIGS = [
    "LEXICAL_ONLY",
    "NEURAL_ONLY",
    "SIMPLE_FUSION",
    "FINAL_HYBRID"
]


def load(name):

    with (DATA / name).open(
        encoding="utf-8-sig",
        newline=""
    ) as f:

        rows = list(csv.DictReader(f))

    for row in rows:
        row["label"] = int(row["label"])
        assert row["label"] in (0, 1)
        assert row["text"].strip()

    return rows


def normalize(text):

    text = unicodedata.normalize("NFKC", text)
    text = text.casefold()
    text = re.sub(r"[^\w\s]", " ", text)

    return " ".join(text.split())


def audit(train, validation, test, challenge):

    def texts(rows):
        return {normalize(r["text"]) for r in rows}

    def groups(rows):
        return {
            r["group"] for r in rows
            if r.get("group")
        }

    result = {
        "train_size": len(train),
        "validation_size": len(validation),
        "test_size": len(test),
        "challenge_size": len(challenge),
        "train_validation_overlap": len(
            texts(train) & texts(validation)
        ),
        "train_test_overlap": len(
            texts(train) & texts(test)
        ),
        "validation_test_overlap": len(
            texts(validation) & texts(test)
        ),
        "train_test_group_overlap": len(
            groups(train) & groups(test)
        ),
        "train_validation_group_overlap": len(
            groups(train) & groups(validation)
        ),
        "validation_test_group_overlap": len(
            groups(validation) & groups(test)
        ),
        "challenge_seen_texts": len(
            texts(challenge) &
            (texts(train) | texts(validation) | texts(test))
        )
    }

    return result


def metrics(y_true, y_pred):

    tn, fp, fn, tp = confusion_matrix(
        y_true,
        y_pred,
        labels=[0, 1]
    ).ravel()

    return {
        "n": len(y_true),
        "accuracy": accuracy_score(y_true, y_pred),
        "precision": precision_score(
            y_true, y_pred, zero_division=0
        ),
        "recall": recall_score(
            y_true, y_pred, zero_division=0
        ),
        "f1": f1_score(
            y_true, y_pred, zero_division=0
        ),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
        "false_positive_rate": (
            float(fp / (fp + tn))
            if fp + tn else 0.0
        ),
        "false_negative_rate": (
            float(fn / (fn + tp))
            if fn + tp else 0.0
        ),
        "confusion_matrix": [
            [int(tn), int(fp)],
            [int(fn), int(tp)]
        ]
    }


def calibrate(scores, labels):

    candidates = []

    for i in range(5, 101):

        threshold = i / 100

        predicted = [
            int(s >= threshold)
            for s in scores
        ]

        m = metrics(labels, predicted)

        if m["precision"] >= 0.85:

            candidates.append({
                "threshold": threshold,
                **m
            })

    if not candidates:

        return {
            "threshold": 0.5,
            "warning": "No threshold reached min precision"
        }

    return max(
        candidates,
        key=lambda m: (
            m["f1"],
            m["precision"],
            m["threshold"]
        )
    )


def evaluate(detector, rows, thresholds, name):

    details = []

    for i, row in enumerate(rows, 1):

        text = row["text"]
        expected = row["label"]

        start = time.perf_counter()
        lex = lexical_signals(text)
        lexical_time = time.perf_counter() - start

        start = time.perf_counter()
        neural = detector.neural.score(text)
        neural_time = time.perf_counter() - start

        lexical = float(lex["score"])

        fusion = (
            detector.alpha * neural
            + (1 - detector.alpha) * lexical
        )

        start = time.perf_counter()
        final = detector.predict(text)
        final_time = time.perf_counter() - start

        result = {
            "dataset": name,
            "id": i,
            "text": text,
            "expected": expected,
            "lexical_score": lexical,
            "neural_score": neural,
            "fusion_score": fusion,
            "final_score": final["frustration_score"],

            "LEXICAL_ONLY": int(
                lexical >= thresholds["LEXICAL_ONLY"]
            ),

            "NEURAL_ONLY": int(
                neural >= thresholds["NEURAL_ONLY"]
            ),

            "SIMPLE_FUSION": int(
                fusion >= detector.threshold
            ),

            "FINAL_HYBRID": int(
                final["frustration_detected"]
            ),

            "lexical_seconds": lexical_time,
            "neural_seconds": neural_time,
            "final_seconds": final_time,

            "explicit_system": lex["explicit_system"],
            "plain_refusal": lex["plain_refusal"],
            "polite_correction": lex["polite_correction"],
            "short_acknowledgement": lex[
                "short_acknowledgement"
            ]
        }

        details.append(result)

        print(
            f"[{name}] {i}/{len(rows)}",
            "Expected:", expected,
            "Lex:", result["LEXICAL_ONLY"],
            "MLP:", result["NEURAL_ONLY"],
            "Fusion:", result["SIMPLE_FUSION"],
            "Final:", result["FINAL_HYBRID"],
            flush=True
        )

    y_true = [r["expected"] for r in details]

    report = {}

    for config in CONFIGS:

        predicted = [
            r[config] for r in details
        ]

        report[config] = metrics(
            y_true, predicted
        )

    for config, field in [
        ("LEXICAL_ONLY", "lexical_seconds"),
        ("NEURAL_ONLY", "neural_seconds"),
        ("FINAL_HYBRID", "final_seconds")
    ]:

        report[config]["mean_latency_seconds"] = (
            sum(r[field] for r in details)
            / len(details)
        )

    report["SIMPLE_FUSION"][
        "estimated_latency_seconds"
    ] = sum(
        r["lexical_seconds"] + r["neural_seconds"]
        for r in details
    ) / len(details)

    report["recovered_by_final_guards"] = [
        r for r in details
        if r["SIMPLE_FUSION"] != r["expected"]
        and r["FINAL_HYBRID"] == r["expected"]
    ]

    report["degraded_by_final_guards"] = [
        r for r in details
        if r["SIMPLE_FUSION"] == r["expected"]
        and r["FINAL_HYBRID"] != r["expected"]
    ]

    report["final_errors"] = [
        r for r in details
        if r["FINAL_HYBRID"] != r["expected"]
    ]

    return report, details


def main():

    train = load("train.csv")
    validation = load("val.csv")
    test = load("test.csv")
    challenge = load("challenge_manual.csv")

    audit_report = audit(
        train, validation, test, challenge
    )

    print("\n=== DATASET AUDIT ===")
    print(json.dumps(audit_report, indent=2))

    detector = WP5Detector(
        model_dir=str(ROOT / "models/frustration")
    )

    assert detector.neural is not None

    # Warm-up outside timed evaluation.
    detector.predict("Bonjour, merci.")

    lexical_scores = []
    neural_scores = []
    labels = []

    print("\n=== VALIDATION CALIBRATION ===")

    for row in validation:

        text = row["text"]

        lexical_scores.append(
            lexical_signals(text)["score"]
        )

        neural_scores.append(
            detector.neural.score(text)
        )

        labels.append(row["label"])

    lex_cal = calibrate(lexical_scores, labels)
    neural_cal = calibrate(neural_scores, labels)

    thresholds = {
        "LEXICAL_ONLY": lex_cal["threshold"],
        "NEURAL_ONLY": neural_cal["threshold"],
        "SIMPLE_FUSION": detector.threshold,
        "FINAL_HYBRID": detector.threshold
    }

    print("Thresholds :", thresholds)
    print("Alpha :", detector.alpha)

    test_report, test_details = evaluate(
        detector,
        test,
        thresholds,
        "SYNTHETIC_TEST"
    )

    challenge_report, challenge_details = evaluate(
        detector,
        challenge,
        thresholds,
        "MANUAL_CHALLENGE"
    )

    report = {
        "audit": audit_report,
        "alpha": detector.alpha,
        "thresholds": thresholds,
        "validation_calibration": {
            "lexical": lex_cal,
            "neural": neural_cal
        },
        "synthetic_test": test_report,
        "manual_challenge": challenge_report,
        "limitations": [
            "Synthetic test is not clinical validation.",
            "Manual challenge was used for development.",
            "All configurations use text only.",
            "Simple fusion latency is estimated.",
            "Existing hybrid parameters are unchanged."
        ]
    }

    OUT.mkdir(parents=True, exist_ok=True)

    all_details = test_details + challenge_details

    with (OUT / "comparison_details.csv").open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(all_details[0])
        )

        writer.writeheader()
        writer.writerows(all_details)

    (OUT / "comparison_metrics.json").write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n=== FINAL COMPARISON ===")

    for name, section in [
        ("SYNTHETIC_TEST", test_report),
        ("MANUAL_CHALLENGE", challenge_report)
    ]:

        print("\n", name)

        for config in CONFIGS:

            m = section[config]

            print(
                config,
                "| Accuracy:", round(m["accuracy"], 4),
                "| F1:", round(m["f1"], 4),
                "| FP:", m["fp"],
                "| FN:", m["fn"]
            )

    print("\nReport :", OUT / "comparison_metrics.json")
    print("No training. No SQLite modification.")


if __name__ == "__main__":
    main()
