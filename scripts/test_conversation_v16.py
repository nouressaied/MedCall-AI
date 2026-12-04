import unittest
from scripts.test_conversation_v15 import RetryTests
from src.agent import wp7, preexam_safety as safety

class NoRetryTests(RetryTests):
    def test_no_then_verified_non(self):
        self.open(); self.audio(.99, 'No')
        self.assertIn('pas bien entendu', self.turn('No'))
        self.assertFalse(safety.passed(self.s))
        self.audio(.95); self.assertIn('information de sécurité', self.turn('Non'))
        self.audio(.95); self.turn('Non'); self.assertTrue(safety.passed(self.s))
        self.d.booking_function.assert_not_called()
    def test_no_twice_transfers(self):
        self.open(); self.audio(.99, 'No'); self.turn('No'); self.turn('No')
        self.assertEqual(wp7.state(self.s)['phase'], 'TRANSFERRED')
        self.assertFalse(safety.passed(self.s)); self.core.assert_called_once()
    def test_no_conflicting_positive_transfers(self):
        self.open(); self.audio(.99, 'Oui'); self.turn('No')
        self.assertEqual(wp7.state(self.s)['phase'], 'TRANSFERRED')
    def test_no_then_positive_transfers(self):
        self.open(); self.audio(.99, 'No'); self.turn('No'); self.audio(.99, 'Oui'); self.turn('Oui')
        self.assertEqual(wp7.state(self.s)['phase'], 'TRANSFERRED')
    def test_no_never_passes(self):
        self.open(); self.audio(.99, 'No'); self.assertFalse(safety.negative('No', self.s))
        self.assertFalse(safety.negative('Non', self.s))

if __name__ == '__main__': unittest.main()
