import unittest
from types import SimpleNamespace as NS
from src.agent import preexam_safety as s

class ContextualSafety(unittest.TestCase):
    def check(self, text, words, expected, modality='Scanner', original=None):
        d=NS(memoire=NS(booking_state='EXAM_CONFIRMED',exam_id='TEST',modality=modality,exam_name=modality))
        session={'booking':d,'_preexam_enabled':True,'_wp2_from_audio':True,
                 '_preexam_original_transcript':text if original is None else original,
                 '_wp2_stt_words':[{'word':w,'probability':p} for w,p in words]}
        s.begin(session)
        self.assertEqual(s.negative(text,session),expected)
        self.assertFalse(s.passed(session))
    def test_human_01(self): self.check('Non.', [('Non.',.606)],False)
    def test_human_02(self): self.check("Non, j'en ai pas.",[('Non,',.7925),('j',.6714),("'en",.9971),('ai',.9736),('pas.',.9985)],True)
    def test_human_03(self): self.check("Non, j'en ai aucune.",[('Non,',.853),('j',.8418),("'en",.998),('ai',.9873),('aucune.',.9976)],True)
    def test_human_04(self): self.check('Non, rien à signaler.', [('Non,',.6143),('rien',.9839),('à',.96),('signaler.',.9675)],True)
    def test_human_05(self): self.check('Non, je ne porte pas de stimulateur.', [('Non,',.7065),('je',.9961),('ne',.9961),('porte',.9985),('pas',.999),('de',.999),('stimulateur.',.8633)],True,'IRM')
    def test_human_06(self): self.check("Je n'ai rien à signaler.",[('Je',.7983),('n',.9971),("'ai",.9993),('rien',.9985),('à',.9746),('signaler.',.9736)],True)
    def test_contradictions(self):
        for t in ['Non, mais je porte un stimulateur cardiaque.','Non, enfin oui.','Oui.','Je ne sais pas.','Peut-être.','Non, je ne suis pas certaine.']:
            with self.subTest(t=t): self.check(t,[(w,.99) for w in t.split()],False)
    def test_low_negation(self): self.check('Non, rien à signaler.', [('Non,',.6),('rien',.4),('à',.99),('signaler.',.99)],False)
    def test_missing_words(self): self.check('Rien à signaler.',[],False)
    def test_incomplete_words(self): self.check('Non, rien à signaler.', [('rien',.99)],False)
    def test_wrong_context(self): self.check('Rien à signaler.', [('Rien',.99),('à',.99),('signaler.',.99)],False,'IRM')
    def test_modified_original(self): self.check('Non.', [('Non.',.99)],False,original='Oui.')
    def test_short_reliable(self): self.check('Non.', [('Non.',.95)],True)
    def test_no(self): self.check('No.', [('No.',.99)],False)
    def test_bad_score(self): self.check('Rien à signaler.', [('Rien',float('nan')),('à',.99),('signaler.',.99)],False)
    def test_retry(self):
        d=NS(memoire=NS(booking_state='EXAM_CONFIRMED',exam_id='TEST',modality='Scanner',exam_name='Scanner'))
        x={'booking':d,'_preexam_enabled':True,'_wp2_from_audio':True,'_preexam_original_transcript':'Non.'}
        s.begin(x)
        self.assertIn('phrase complète',s.retry_uncertain_negative('Non.',x))
        self.assertIsNone(s.retry_uncertain_negative('Non.',x))
        self.assertFalse(s.passed(x))

if __name__=='__main__': unittest.main()
