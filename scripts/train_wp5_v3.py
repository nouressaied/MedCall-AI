import csv
import json
import random
import copy

from pathlib import Path

import numpy as np
import torch

from sentence_transformers import SentenceTransformer

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

from src.frustration.neural_detector import (
    EMBEDDING_MODEL,
    make_mlp
)

DATA = Path("data/frustration_v3")
MODELS = Path("models/frustration_v3")
RESULTS = Path("results/wp5_v3")

MODELS.mkdir(parents=True, exist_ok=True)
RESULTS.mkdir(parents=True, exist_ok=True)

SEED = 42
MAX_EPOCHS = 30
PATIENCE = 5
BATCH = 32
LR = 0.001
DROPOUT = 0.2

device = "cuda" if torch.cuda.is_available() else "cpu"

def reset_seed():
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)

    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(SEED)

def load(name):
    with (DATA / name).open(
        encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))

train = load("train.csv")
val = load("val.csv")

assert len(train) == 347
assert len(val) == 94

assert not (
    {r["group"] for r in train}
    & {r["group"] for r in val}
)

reset_seed()

print("DEVICE :", device)
print("TRAIN :", len(train))
print("VALIDATION :", len(val))

encoder = SentenceTransformer(
    EMBEDDING_MODEL,
    device=device
)

print("\nPRECALCUL DES EMBEDDINGS")

xt = encoder.encode(
    [r["text"] for r in train],
    normalize_embeddings=True,
    convert_to_numpy=True,
    batch_size=32,
    show_progress_bar=True
)

xv = encoder.encode(
    [r["text"] for r in val],
    normalize_embeddings=True,
    convert_to_numpy=True,
    batch_size=32,
    show_progress_bar=True
)

X_train = torch.tensor(
    xt, dtype=torch.float32, device=device
)

X_val = torch.tensor(
    xv, dtype=torch.float32, device=device
)

y_train = torch.tensor(
    [int(r["label"]) for r in train],
    dtype=torch.float32,
    device=device
).unsqueeze(1)

y_val = torch.tensor(
    [int(r["label"]) for r in val],
    dtype=torch.float32,
    device=device
).unsqueeze(1)

criterion = torch.nn.BCEWithLogitsLoss()

def evaluate(model, X, y):

    model.eval()

    with torch.inference_mode():

        logits = model(X)
        loss = criterion(logits, y).item()

        probs = torch.sigmoid(logits)

        p = (probs >= 0.5).int().cpu().numpy().ravel()
        truth = y.int().cpu().numpy().ravel()

    tn, fp, fn, tp = confusion_matrix(
        truth, p, labels=[0, 1]
    ).ravel()

    return {
        "loss": float(loss),
        "accuracy": float(accuracy_score(truth, p)),
        "precision": float(
            precision_score(truth, p, zero_division=0)
        ),
        "recall": float(
            recall_score(truth, p, zero_division=0)
        ),
        "f1": float(
            f1_score(truth, p, zero_division=0)
        ),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp)
    }

summaries = []
history = []

for hidden in [32, 64, 128]:

    reset_seed()

    exp = f"mlp_{hidden}"

    print("\n" + "=" * 70)
    print("EXPERIENCE :", exp)
    print("=" * 70)

    model = make_mlp(
        X_train.shape[1],
        hidden=hidden,
        dropout=DROPOUT
    ).to(device)

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=LR,
        weight_decay=0.01
    )

    best_loss = float("inf")
    best_epoch = 0
    best_state = None
    no_improvement = 0

    for epoch in range(1, MAX_EPOCHS + 1):

        model.train()

        indices = torch.randperm(
            len(X_train), device=device
        )

        for idx in indices.split(BATCH):

            optimizer.zero_grad()

            logits = model(X_train[idx])

            loss = criterion(
                logits,
                y_train[idx]
            )

            loss.backward()
            optimizer.step()

        train_metrics = evaluate(
            model, X_train, y_train
        )

        val_metrics = evaluate(
            model, X_val, y_val
        )

        history.append({
            "experiment": exp,
            "epoch": epoch,
            "train_loss": train_metrics["loss"],
            "val_loss": val_metrics["loss"],
            "train_accuracy": train_metrics["accuracy"],
            "val_accuracy": val_metrics["accuracy"],
            "train_f1": train_metrics["f1"],
            "val_f1": val_metrics["f1"],
            "val_fp": val_metrics["fp"],
            "val_fn": val_metrics["fn"]
        })

        print(
            f"Epoch {epoch:02d} | "
            f"Train loss={train_metrics['loss']:.4f} | "
            f"Val loss={val_metrics['loss']:.4f} | "
            f"Train F1={train_metrics['f1']:.4f} | "
            f"Val F1={val_metrics['f1']:.4f}"
        )

        if val_metrics["loss"] < best_loss - 0.0001:

            best_loss = val_metrics["loss"]
            best_epoch = epoch

            best_state = {
                k: v.detach().cpu().clone()
                for k, v in model.state_dict().items()
            }

            no_improvement = 0

        else:
            no_improvement += 1

        if no_improvement >= PATIENCE:

            print("EARLY STOPPING :", epoch)
            break

    model.load_state_dict(best_state)

    final_train = evaluate(
        model, X_train, y_train
    )

    final_val = evaluate(
        model, X_val, y_val
    )

    folder = MODELS / exp
    folder.mkdir(exist_ok=True)

    torch.save(
        best_state,
        folder / "mlp.pt"
    )

    config = {
        "embedding_model": EMBEDDING_MODEL,
        "embedding_dim": int(X_train.shape[1]),
        "hidden": hidden,
        "dropout": DROPOUT,
        "best_epoch": best_epoch,
        "seed": SEED
    }

    (folder / "model_config.json").write_text(
        json.dumps(config, indent=2),
        encoding="utf-8"
    )

    summary = {
        "experiment": exp,
        "hidden": hidden,
        "best_epoch": best_epoch,
        "epochs_executed": epoch,
        "parameters": sum(
            p.numel() for p in model.parameters()
        ),
        "train": final_train,
        "validation": final_val,
        "accuracy_gap": (
            final_train["accuracy"]
            - final_val["accuracy"]
        ),
        "f1_gap": (
            final_train["f1"]
            - final_val["f1"]
        )
    }

    summaries.append(summary)

    (folder / "training_summary.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    print("\nMEILLEURE EPOCH :", best_epoch)
    print("TRAIN :", final_train)
    print("VALIDATION :", final_val)

with (RESULTS / "training_history.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as f:

    writer = csv.DictWriter(
        f, fieldnames=list(history[0])
    )

    writer.writeheader()
    writer.writerows(history)

(RESULTS / "experiments_summary.json").write_text(
    json.dumps(summaries, indent=2),
    encoding="utf-8"
)

print("\n========== COMPARAISON DES EXPERIENCES ==========")

for s in summaries:

    print(
        s["experiment"],
        "| Epoch :", s["best_epoch"],
        "| Train Acc :", round(s["train"]["accuracy"], 4),
        "| Val Acc :", round(s["validation"]["accuracy"], 4),
        "| Val Precision :", round(s["validation"]["precision"], 4),
        "| Val Recall :", round(s["validation"]["recall"], 4),
        "| Val F1 :", round(s["validation"]["f1"], 4),
        "| Val Loss :", round(s["validation"]["loss"], 4),
        "| FP :", s["validation"]["fp"],
        "| FN :", s["validation"]["fn"],
        "| F1 Gap :", round(s["f1_gap"], 4)
    )

best = max(
    summaries,
    key=lambda s: (
        s["validation"]["f1"],
        s["validation"]["precision"],
        -s["validation"]["loss"],
        -s["parameters"]
    )
)

(RESULTS / "selected_candidate.json").write_text(
    json.dumps(best, indent=2),
    encoding="utf-8"
)

print("\nCANDIDAT RETENU :", best["experiment"])
print("F1 VALIDATION :", best["validation"]["f1"])

print("\nENTRAINEMENT WP5 V3 TERMINE.")
print("MODELES :", MODELS)
print("RESULTATS :", RESULTS)
