import csv
import json
import numpy as np

from pathlib import Path
from unittest.mock import patch
from src.frustration import WP5Detector

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

results = Path("results/wp5_v3")

selected = json.loads(
    (results / "selected_candidate.json").read_text(
        encoding="utf-8"
    )
)

model_dir = (
    Path("models/frustration_v3")
    / selected["experiment"]
)

detector = WP5Detector(model_dir=model_dir)

assert detector.neural is not None

with open(
    "data/frustration_v3/val.csv",
    encoding="utf-8-sig",
    newline=""
) as f:
    rows = list(csv.DictReader(f))

texts = [r["text"] for r in rows]
y = [int(r["label"]) for r in rows]

print("MODELE :", model_dir)
print("VALIDATION :", len(rows))

# Precalcul des scores neuronaux.
cache = {
    text: detector.neural.score(text)
    for text in texts
}

candidates = []

with patch.object(
    detector.neural,
    "score",
    side_effect=lambda text: cache[text]
):

    for alpha in [0.5, 0.6, 0.7, 0.8, 0.9]:

        detector.alpha = alpha

        for threshold in np.round(
            np.arange(0.30, 0.801, 0.025),
            3
        ):

            detector.threshold = float(threshold)

            predictions = [
                int(
                    detector.predict(text)[
                        "frustration_detected"
                    ]
                )
                for text in texts
            ]

            tn, fp, fn, tp = confusion_matrix(
                y, predictions, labels=[0, 1]
            ).ravel()

            candidates.append({
                "alpha": float(alpha),
                "threshold": float(threshold),
                "accuracy": float(
                    accuracy_score(y, predictions)
                ),
                "precision": float(
                    precision_score(
                        y, predictions,
                        zero_division=0
                    )
                ),
                "recall": float(
                    recall_score(
                        y, predictions,
                        zero_division=0
                    )
                ),
                "f1": float(
                    f1_score(
                        y, predictions,
                        zero_division=0
                    )
                ),
                "tn": int(tn),
                "fp": int(fp),
                "fn": int(fn),
                "tp": int(tp)
            })

feasible = [
    r for r in candidates
    if r["precision"] >= 0.85
]

if not feasible:
    raise RuntimeError(
        "Aucune configuration ne satisfait la precision minimale."
    )

best = max(
    feasible,
    key=lambda r: (
        r["f1"],
        r["precision"],
        r["recall"]
    )
)

print("\n========== CALIBRATION V3 ==========")
print("CONFIGURATIONS TESTEES :", len(candidates))
print("CONFIGURATIONS ACCEPTABLES :", len(feasible))

for key, value in best.items():
    print(key, ":", value)

config = {
    "alpha": best["alpha"],
    "threshold": best["threshold"],
    "min_precision_requested": 0.85,
    "val_precision": best["precision"],
    "val_recall": best["recall"],
    "val_f1": best["f1"],
    "caution": "Calibration on synthetic validation data"
}

(model_dir / "threshold.json").write_text(
    json.dumps(config, indent=2),
    encoding="utf-8"
)

(results / "calibration_summary.json").write_text(
    json.dumps(best, indent=2),
    encoding="utf-8"
)

with (results / "calibration_grid.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as f:

    writer = csv.DictWriter(
        f, fieldnames=list(candidates[0])
    )

    writer.writeheader()
    writer.writerows(candidates)

print("\nCALIBRATION TERMINEE.")
print("MODELE CALIBRE :", model_dir)
