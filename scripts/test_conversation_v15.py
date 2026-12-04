"""V15: conservative retry for uncertain negative audio replies."""
import unittest
from scripts import test_conversation_v14 as v14
from src.agent import wp7, preexam_safety as safety

class RetryTests(v14.SafetyTests):
    def audio(self, score=None, original='Non'):
        self.s.update(_wp2_from_audio=True, _preexam_original_transcript=original,
                       _wp2_stt_words=[] if score is None else [{'word':'Non.', 'probability':score}])
    def test_scanner_missing_confidence_then_reliable(self):
        self.d.memoire.exam_name='Scanner thoracique';self.d.memoire.modality='Scanner'
        self.turn('Oui');self.audio()
        self.assertIn('pas bien entendu',self.turn('Non'))
        self.assertFalse(safety.passed(self.s));self.core.assert_called_once()
        self.audio(.95);self.assertIn('Quel jour',self.turn('Non'))
        self.assertTrue(safety.passed(self.s));self.d.booking_function.assert_not_called()
    def test_retry_positive_transfers(self):
        self.open();self.audio(.4);self.turn('Non');self.audio(.99, 'Oui')
        self.turn('Oui');self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')
        self.assertFalse(safety.passed(self.s));self.core.assert_called_once()
    def test_missing_confidence_twice_transfers(self):
        self.open();self.audio();self.turn('Non');self.turn('Non')
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_called_once()
    def test_retry_per_question(self):
        self.open();self.audio(.4);self.turn('Non');self.audio(.95);self.turn('Non')
        self.audio(.4);self.assertIn('pas bien entendu',self.turn('Non'))
        self.audio(.95);self.turn('Non');self.assertTrue(safety.passed(self.s))
    def test_conflicting_original_no_retry(self):
        self.open();self.audio(.95, 'Oui');self.turn('Non')
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_called_once()

if __name__=='__main__': unittest.main()
