import unittest
from scripts import test_conversation_v15 as v15
from src.agent import wp7, preexam_safety as safety

class NaturalNegatives(v15.RetryTests):
    def scanner(self):
        self.d.memoire.exam_name = 'Scanner thoracique'
        self.d.memoire.modality = 'Scanner'
        self.assertIn('information de sécurité', self.turn('Oui'))

    def test_natural_scanner_negatives(self):
        for text in ["Non, j'en ai aucune", "Non, j'en ai pas", "Non, je n'en ai aucune", "Non, rien à signaler", "Non, je n'ai aucune information de sécurité à signaler", "Non, je n'ai rien à signaler, merci", "Non merci", "Rien à signaler"]:
            with self.subTest(text=text):
                self.d.memoire.booking_state='EXAM_TO_CONFIRM'; self.s.pop(safety.KEY,None)
                self.scanner(); self.audio(.95,text)
                self.assertTrue(safety.negative_form(text,self.s))
                if 'non' in text.lower():
                    self.assertIn('Quel jour',self.turn(text)); self.assertTrue(safety.passed(self.s))
                else:
                    self.s['_wp2_stt_words']=[]
                    self.assertIn('pas bien entendu',self.turn(text));self.assertFalse(safety.passed(self.s))
                self.d.booking_function.assert_not_called()

    def test_natural_low_confidence_retry(self):
        self.scanner(); text="Non, j'en ai aucune"; self.audio(.4,text)
        self.assertIn('pas bien entendu',self.turn(text)); self.assertFalse(safety.passed(self.s))
        self.audio(.95,'Non'); self.assertIn('Quel jour',self.turn('Non')); self.assertTrue(safety.passed(self.s))

    def test_contradictions(self):
        for text in ["Non, mais je porte un stimulateur", "Non, j'en ai aucune sauf une allergie", "Non, rien à signaler sauf une douleur", "Non, je ne sais pas", "Non, peut-être", "Oui", "Non, j'en ai une", "Non, j'en ai aucune ? je crois"]:
            with self.subTest(text=text):
                self.d.memoire.booking_state='EXAM_TO_CONFIRM'; self.s.pop(safety.KEY,None)
                self.s.pop('_wp7',None); self.scanner(); self.audio(.99,text)
                self.turn(text); self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED'); self.assertFalse(safety.passed(self.s));self.d.booking_function.assert_not_called()

    def test_original_contradiction(self):
        self.scanner();self.audio(.99,'Oui mais je ne sais pas')
        self.turn("Non, j'en ai aucune");self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')

    def test_mri_specific(self):
        self.open();self.audio(.99,'Non, je ne porte pas de stimulateur cardiaque')
        self.assertIn('information de sécurité',self.turn('Non, je ne porte pas de stimulateur cardiaque'))
        self.audio(.99,'Non, rien à signaler');self.turn('Non, rien à signaler');self.assertTrue(safety.passed(self.s))

if __name__=='__main__': unittest.main()
