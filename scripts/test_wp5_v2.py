"""Tests de robustesse WP5 V2, sans MLP ni Ollama."""
import csv, unittest
from pathlib import Path
from src.frustration.hybrid_detector import WP5Detector
from src.frustration.lexical_detector import lexical_signals
ROOT=Path(__file__).resolve().parents[1]
class FakeNet:
    def score(self,text):return .99
class Checks(unittest.TestCase):
    def setUp(self):
        self.d=WP5Detector(model_dir=ROOT/'__no_models_v2__',load_neural=False)
        self.d.neural=FakeNet()
    def test_plain_refusal_neutral_even_model_confident(self):
        for text in ['Aucun de ces horaires ne me convient.', 'Aucun des créneaux proposés ne me convient.', 'Je préfère la semaine prochaine.', 'Ces horaires ne me conviennent pas.']:
            with self.subTest(text=text):
                self.assertEqual(self.d.predict(text)['label'],'NEUTRAL')
                self.assertTrue(self.d.predict(text)['plain_refusal_guard'])
    def test_explicit_system_complaint_still_frustrated(self):
        for text in ['Je vous ai déjà dit que ces horaires ne me conviennent pas !', 'Arrêtez de me proposer les mêmes créneaux !']:
            with self.subTest(text=text):self.assertEqual(self.d.predict(text)['label'],'FRUSTRATED')
    def test_dataset_size_and_split_leakage(self):
        with (ROOT/'data/frustration/dataset.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
        self.assertGreaterEqual(len(rows),350)
        groups={}; texts={}
        for r in rows:
            self.assertIn(r['label'],['0','1'])
            g=r['group']; s=r['split']; t=r['text'].strip().casefold()
            self.assertIn(s,['train','val','test'])
            self.assertTrue(g not in groups or groups[g]==s)
            self.assertNotIn(t,texts)
            groups[g]=s; texts[t]=s
    def test_v1_test_held_out(self):
        def rd(path):
            with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
        orig=rd(ROOT/'data/frustration/v1_original/test.csv')
        current=rd(ROOT/'data/frustration/test.csv')
        self.assertTrue(orig)
        self.assertTrue(set(x['text'] for x in orig).issubset(set(x['text'] for x in current)))
if __name__=='__main__':unittest.main(verbosity=2)
