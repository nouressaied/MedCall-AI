"""Non-régression ciblée des correctifs WP5/WP6. Aucune écriture SQLite."""
import unittest
from unittest.mock import patch
from src.frustration.lexical_detector import lexical_signals
from src.frustration.hybrid_detector import WP5Detector
from src.agent.conversation_state import CalendarPreferences
from src.agent.smart_booking_dialogue import SmartBookingDialogue


class FinalFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detector = WP5Detector()

    def test_oui_neutre(self):
        for text in ('oui', 'Oui.', 'Exactement.', "D'accord", 'Je confirme'):
            with self.subTest(text=text):
                self.assertEqual(self.detector.predict(text)['label'], 'NEUTRAL')

    def test_frustration_non_masquee(self):
        for text in ('Je vous ai déjà dit trois fois que je ne sais pas !',
                     'Arrêtez de répéter la même question !'):
            with self.subTest(text=text):
                self.assertEqual(self.detector.predict(text)['label'], 'FRUSTRATED')

    def test_refus_neutre(self):
        self.assertEqual(self.detector.predict('Aucun de ces horaires ne me convient.')['label'], 'NEUTRAL')

    def test_exclusions_multiples(self):
        c=CalendarPreferences()
        c.update('la semaine prochaine sauf lundi et samedi')
        self.assertEqual(c.week_scope,'NEXT_WEEK')
        self.assertEqual(c.excluded_weekdays,{0,5})

    def test_exclusion_simple(self):
        c=CalendarPreferences()
        c.update('cette semaine sauf samedi')
        self.assertEqual(c.excluded_weekdays,{5})

    def test_correction_lateralite_via_wp4(self):
        d=SmartBookingDialogue(allow_booking=False)
        d.memoire.booking_state='EXAM_TO_CONFIRM'
        d.memoire.modality='IRM'
        d.memoire.anatomy='genou'
        d.memoire.laterality='gauche'
        d.memoire.exam_id='EX002'
        d.memoire.exam_name='IRM du genou gauche'
        with patch('src.exams.matcher.rechercher_examen_par_entites', return_value={
            'status':'PENDING_CONFIRMATION',
            'exam':{'exam_id':'EX_TEST_DROIT','nom_examen':'IRM du genou droit'},
        }) as matcher:
            with patch.object(d.memoire, 'set_exam', side_effect=lambda eid,name: (
                setattr(d.memoire,'exam_id',eid),
                setattr(d.memoire,'exam_name',name),
                setattr(d.memoire,'booking_state','EXAM_TO_CONFIRM'))):
                result=d._corriger_lateralite_avant_confirmation('Non, je voulais le genou droit, merci.')
        self.assertTrue(matcher.called)
        self.assertEqual(result['status'],'EXAM_TO_CONFIRM')
        self.assertIn('genou droit', result['answer'])
        self.assertEqual(d.memoire.laterality,'droite')
        self.assertEqual(d.memoire.exam_id,'EX_TEST_DROIT')

    def test_correction_wp4_absente_pas_de_faux_examen(self):
        d=SmartBookingDialogue(allow_booking=False)
        d.memoire.booking_state='EXAM_TO_CONFIRM'
        d.memoire.modality='IRM'; d.memoire.anatomy='genou'
        d.memoire.laterality='gauche';d.memoire.exam_id='EX002'
        with patch('src.exams.matcher.rechercher_examen_par_entites', return_value={'status':'NEED_CLARIFICATION'}):
            result=d._corriger_lateralite_avant_confirmation('Non, je voulais le genou droit, merci.')
        self.assertEqual(result['status'],'NEED_CLARIFICATION')
        self.assertEqual(d.memoire.exam_id,'EX002')

if __name__=='__main__':unittest.main(verbosity=2)
