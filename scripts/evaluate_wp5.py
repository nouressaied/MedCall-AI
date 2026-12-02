"""Évaluation hors entraînement sur TEST tenu à l'écart du choix de seuil."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix, classification_report
    from src.frustration import WP5Detector
    path = ROOT / "data/frustration/test.csv"
    with path.open(encoding="utf-8-sig", newline="") as f: rows = list(csv.DictReader(f))
    predictions = []
    model = WP5Detector(model_dir=ROOT / "models/frustration")
    if model.neural is None:
        raise RuntimeError("Entraîner le MLP avant évaluation: python -m scripts.train_wp5")
    for i,r in enumerate(rows):
        verdict=model.predict(r["text"])
        predictions.append({**r, "prediction":int(verdict["frustration_detected"]),
                            "score":verdict["frustration_score"], "source":verdict["source"]})
        if (i+1)%50==0:print(f"[WP5] Évaluation {i+1}/{len(rows)}")
    y=[int(r["label"]) for r in rows]; p=[r["prediction"] for r in predictions]
    acc=accuracy_score(y,p)
    precision,recall,f1,_=precision_recall_fscore_support(y,p,average="binary",zero_division=0)
    print(f"[WP5] Accuracy={acc:.4f} Precision={precision:.4f} Recall={recall:.4f} F1={f1:.4f}")
    print("[WP5] Matrice de confusion [[TN,FP],[FN,TP]]:", confusion_matrix(y,p,labels=[0,1]).tolist())
    print(classification_report(y,p,labels=[0,1],target_names=["NO_SYSTEM_FRUSTRATION", "SYSTEM_FRUSTRATION"],zero_division=0))
    report={"dataset":"SYNTHETIC_TEST", "n_test":len(rows), "accuracy":acc,
            "precision":precision,"recall":recall,"f1":f1,
            "confusion_matrix":confusion_matrix(y,p,labels=[0,1]).tolist()}
    out=ROOT / "models/frustration"; out.mkdir(exist_ok=True,parents=True)
    (out / "evaluation_test.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    with (out / "predictions_test.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["text","label","prediction","score","group","split","source"])
        w.writeheader(); w.writerows({k:r[k] for k in w.fieldnames} for r in predictions)

if __name__=="__main__":main()
