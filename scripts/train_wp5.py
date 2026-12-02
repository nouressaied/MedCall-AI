"""Entraîne une tête MLP sur embeddings multilingues figés et calibre le seuil.
Utilisation: python -m scripts.train_wp5 --epochs 15
Requiert torch, sentence-transformers, numpy, scikit-learn.
"""
import argparse
import csv
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        data = list(csv.DictReader(f))
    assert data, f"Vide : {path}"
    return [r["text"] for r in data], [int(r["label"]) for r in data]


def run(args):
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer
    from sklearn.metrics import f1_score, precision_score, recall_score, confusion_matrix
    from src.frustration.neural_detector import EMBEDDING_MODEL, make_mlp
    from src.frustration.lexical_detector import lexical_signals

    random.seed(args.seed); np.random.seed(args.seed); torch.manual_seed(args.seed)
    data_dir = ROOT / "data/frustration"
    out = ROOT / "models/frustration"
    out.mkdir(parents=True, exist_ok=True)
    texts_tr, y_tr = read_csv(data_dir / "train.csv")
    texts_val, y_val = read_csv(data_dir / "val.csv")
    device = "cuda" if torch.cuda.is_available() and not args.cpu else "cpu"
    print(f"[WP5] Encodeur {EMBEDDING_MODEL}; device={device}; train={len(y_tr)}; val={len(y_val)}")
    encoder = SentenceTransformer(EMBEDDING_MODEL, device=device)
    xt = encoder.encode(texts_tr, batch_size=args.embedding_batch, convert_to_numpy=True,
                        normalize_embeddings=True, show_progress_bar=True)
    xv = encoder.encode(texts_val, batch_size=args.embedding_batch, convert_to_numpy=True,
                        normalize_embeddings=True, show_progress_bar=True)
    X = torch.tensor(xt, dtype=torch.float32, device=device)
    Y = torch.tensor(y_tr, dtype=torch.float32, device=device).unsqueeze(1)
    V = torch.tensor(xv, dtype=torch.float32, device=device)
    net = make_mlp(X.shape[1], hidden=args.hidden, dropout=args.dropout).to(device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=0.01)
    criterion = torch.nn.BCEWithLogitsLoss()
    best = (-1, None, None)
    for epoch in range(args.epochs):
        net.train()
        indices = torch.randperm(len(Y), device=device)
        losses = []
        for ix in indices.split(args.batch):
            optimizer.zero_grad()
            loss = criterion(net(X[ix]), Y[ix]); loss.backward(); optimizer.step()
            losses.append(loss.item())
        net.eval()
        with torch.inference_mode():
            probs = torch.sigmoid(net(V)).cpu().numpy().reshape(-1)
        score = f1_score(y_val, (probs >= 0.5).astype(int), zero_division=0)
        print(f"Epoch {epoch+1:02d}/{args.epochs}: loss={np.mean(losses):.4f}, F1_val@0.5={score:.4f}")
        if score > best[0]:
            best = (score, {k: t.detach().cpu().clone() for k,t in net.state_dict().items()}, epoch+1)
    net.load_state_dict(best[1]); net.eval()
    with torch.inference_mode():
        probs = torch.sigmoid(net(V)).cpu().numpy().reshape(-1)
    lex_signals = [lexical_signals(x) for x in texts_val]
    lex = np.asarray([v["score"] for v in lex_signals])
    plain_refusal = np.asarray([v.get("plain_refusal",False) for v in lex_signals])
    # Seuil optimisé sur VAL seulement; contrainte de précision pour éviter des escalades abusives.
    results = []
    for alpha in (0.6, 0.7, 0.8, 0.9, 1.0):
        fused = np.maximum(alpha * probs + (1-alpha)*lex, np.where(lex >= 0.72, lex, 0.0))
        for threshold in np.round(np.arange(0.35, 0.951, 0.025), 3):
            fused = np.where(plain_refusal, np.minimum(fused, max(0.0, threshold-0.01)), fused)
            yp = (fused >= threshold).astype(int)
            precision = precision_score(y_val, yp, zero_division=0)
            recall = recall_score(y_val, yp, zero_division=0)
            f1 = f1_score(y_val, yp, zero_division=0)
            results.append((precision >= args.min_precision, f1, precision, recall, float(threshold), alpha))
    feasible = [r for r in results if r[0]]
    chosen = max(feasible or results, key=lambda r:(r[1],r[2],r[3]))
    _, f1, precision, recall, threshold, alpha = chosen
    print(f"[WP5] Choix sur validation: alpha={alpha} seuil={threshold:.3f} P={precision:.3f} R={recall:.3f} F1={f1:.3f}")
    torch.save(best[1], out / "mlp.pt")
    (out / "model_config.json").write_text(json.dumps({
        "embedding_model": EMBEDDING_MODEL, "embedding_dim": int(X.shape[1]),
        "hidden": args.hidden, "dropout": args.dropout, "best_epoch": best[2], "seed": args.seed
    }, indent=2), encoding="utf-8")
    (out / "threshold.json").write_text(json.dumps({
        "alpha": alpha, "threshold": threshold, "min_precision_requested": args.min_precision,
        "val_precision": precision, "val_recall": recall, "val_f1": f1,
        "caution": "Calibration sur corpus synthétique uniquement; validation humaine obligatoire"
    }, indent=2), encoding="utf-8")
    print("[WP5] Modèle et seuil sauvegardés : models/frustration/")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--epochs", type=int, default=15)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--embedding-batch", type=int, default=16)
    p.add_argument("--hidden", type=int, default=128)
    p.add_argument("--dropout", type=float, default=0.2)
    p.add_argument("--lr", type=float, default=0.001)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--min-precision", type=float, default=0.85)
    p.add_argument("--cpu", action="store_true")
    run(p.parse_args())
