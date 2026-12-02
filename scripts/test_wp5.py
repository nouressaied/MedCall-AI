"""Tests rapides sans téléchargement de Transformers ni accès SQLite."""
import csv
import unittest
from pathlib import Path
from src.frustration.hybrid_detector import WP5Detector
from src.frustration.lexical_detector import lexical_signals
ROOT=Path(__file__).resolve().parents[1]


class Checks(unittest.TestCase):
    def setUp(self): self.detector=WP5Detector(model_dir=ROOT/"__untrained_models__",load_neural=False)
    def test_direct_anger(self):
        p=self.detector.predict("Je vous ai déjà dit que je ne sais pas !")
        self.assertTrue(p["frustration_detected"])
        self.assertEqual(p["target"],"SYSTEM")
    def test_uncertainty_not_frustration(self):
        self.assertFalse(self.detector.predict("Je ne sais pas quelle région") ["frustration_detected"])
    def test_medical_anxiety_not_frustration(self):
        self.assertFalse(self.detector.predict("Je suis inquiet pour les résultats de mon IRM")["frustration_detected"])
    def test_other_target(self):
        self.assertFalse(self.detector.predict("Je suis en colère contre mon médecin")["frustration_detected"])
    def test_direct_repetition(self):
        self.assertTrue(self.detector.predict("Arrêtez de répéter la même question !")["frustration_detected"])
    def test_plain_rejection(self):
        self.assertFalse(self.detector.predict("Aucun de ces créneaux ne me convient")["frustration_detected"])
    def test_no_neural_is_transparent(self):
        self.assertEqual(self.detector.predict("Bonjour")["source"],"LEXICAL_ONLY_UNTRAINED")
    def test_no_ollama(self):
        self.assertNotIn("llm_calls",self.detector.predict("bonjour"))
    def test_dataset_large(self):
        with (ROOT / "data/frustration/dataset.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        self.assertGreaterEqual(len(rows),200)
    def test_no_group_leakage(self):
        with (ROOT / "data/frustration/dataset.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        seen={}
        for r in rows:
            if r["group"] in seen: self.assertEqual(seen[r["group"]],r["split"])
            seen[r["group"]]=r["split"]
    def test_mock_neural_high_score(self):
        class FakeNet:
            def score(self, text): return 0.98
        self.detector.neural=FakeNet()
        verdict=self.detector.predict("Votre système me bloque sans arrêt")
        self.assertTrue(verdict["frustration_detected"])
        self.assertEqual(verdict["source"],"HYBRID_MLP_LEXICON")

    def test_mock_neural_low_score(self):
        class FakeNet:
            def score(self, text): return 0.02
        self.detector.neural=FakeNet()
        verdict=self.detector.predict("Bonjour, quel est votre adresse ?")
        self.assertFalse(verdict["frustration_detected"])

    def test_pytorch_mlp_smoke(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch non installé")
        from src.frustration.neural_detector import make_mlp
        mlp=make_mlp(8,hidden=4)
        inputs=torch.randn(5,8)
        y=torch.tensor([[0.],[1.],[0.],[1.],[0.]])
        loss=torch.nn.BCEWithLogitsLoss()(mlp(inputs),y)
        loss.backward()
        self.assertTrue(torch.isfinite(loss).item())
        self.assertIsNotNone(mlp[0].weight.grad)

    def test_labels(self):
        with (ROOT / "data/frustration/dataset.csv").open(encoding="utf-8-sig") as f:
            labels={r["label"] for r in csv.DictReader(f)}
        self.assertEqual(labels,{"0","1"})


if __name__=="__main__":unittest.main(verbosity=2)
