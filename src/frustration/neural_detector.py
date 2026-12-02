"""Embeddings multilingues figés + tête MLP PyTorch entraînée localement."""
from pathlib import Path
import json

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def make_mlp(dimension: int, hidden: int = 128, dropout: float = 0.2):
    import torch.nn as nn
    return nn.Sequential(nn.Linear(dimension, hidden), nn.ReLU(), nn.Dropout(dropout), nn.Linear(hidden, 1))


class NeuralFrustrationDetector:
    def __init__(self, model_dir="models/frustration", device="cpu"):
        import torch
        from sentence_transformers import SentenceTransformer
        self.path = Path(model_dir)
        cfg = json.loads((self.path / "model_config.json").read_text(encoding="utf-8"))
        self.encoder = SentenceTransformer(cfg["embedding_model"], device=device)
        self.net = make_mlp(cfg["embedding_dim"], cfg["hidden"], cfg["dropout"])
        # Load only tensor weights, not arbitrary pickled objects.
        weights = torch.load(self.path / "mlp.pt", map_location="cpu", weights_only=True)
        self.net.load_state_dict(weights)
        self.net.eval()
        self.device = device
        self.torch = torch

    def score(self, message: str) -> float:
        v = self.encoder.encode([message], convert_to_numpy=True, normalize_embeddings=True)[0]
        with self.torch.inference_mode():
            logits = self.net(self.torch.as_tensor(v, dtype=self.torch.float32).unsqueeze(0))
            return float(self.torch.sigmoid(logits).item())
