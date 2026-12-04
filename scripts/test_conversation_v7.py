"""Real dialogue functions, mocked models/readers; no production DB."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from scripts.test_conversation_v3 import dialogue, load_core
from src.agent import wp7
from src.agent.conversation_v3 import correction_target
from src.audio.temporal_confirmation import confirmer_temporel

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        p=patch.object(wp7,'AUDIT',Path(tmp.name)/'audit.jsonl');p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'MEDCALL_CONVERSATION_V4':'1'});p.start();self.addCleanup(p.stop)
        self.d=dialogue('AWAITING_CONFIRMATION');m=self.d.memoire
        m.patient_name='Patient Fictif';m.slot_id=123;m.date='2026-12-08';m.time='11:00'
        self.s={'booking':self.d,'cancellation':None};self.core=load_core()['traiter_message']
        self.pred=Mock(return_value={'frustration_detected':True,'frustration_score':.95})
        self.sec=Mock(return_value={'status':'CONTINUE'})
    def turn(self,t):
        return wp7.turn(t,self.s,lambda t,s:confirmer_temporel(t,s,self.core,from_audio=True),self.pred,self.sec)
    def tearDown(self):self.d.booking_function.assert_not_called()
    def test_name_variants(self):
        for t in ['Non, j’ai mal interprété mon nom','Ce n’est pas mon nom','Je me suis trompée de nom','Vous avez mal compris mon prénom','Je voudrais corriger mon nom','Mon nom est incorrect']:
            self.assertEqual(correction_target(t),'name',t)
    def test_name_and_keyboard(self):
        self.assertIn('clavier',self.turn('Non, j’ai mal interprété mon nom.'))
        m=self.d.memoire;self.assertEqual((m.booking_state,m.slot_id,m.date,m.time,m.exam_id,m.patient_name),('SLOT_SELECTED',123,'2026-12-08','11:00','EX001',None));self.pred.assert_not_called()
    def test_ambiguous_no_implicit_yes(self):
        self.assertIn('Quelle information',self.turn('Je me suis trompée'))
        self.assertIn('Quelle information',self.turn('Oui, je confirme'))
        self.assertIn('clavier',self.turn('Le nom'));self.assertIsNone(self.d.memoire.patient_name)
    def test_ambiguous_abandon(self):
        self.turn('Je me suis trompée');self.assertIn('Quelle information',self.turn('Non'));self.assertEqual(self.d.memoire.slot_id,123);self.assertIn('aucun nouveau rendez-vous',self.turn('Annulez').lower());self.assertFalse(self.s['booking'].memoire.slot_id)
    def test_date_invalidates_old_slot(self):
        self.assertIn('nouvelle date',self.turn('Non, ce n’est pas la bonne date'))
        m=self.d.memoire;self.assertEqual((m.booking_state,m.slot_id,m.date,m.time,m.patient_name,m.exam_id),('EXAM_CONFIRMED',None,None,None,'Patient Fictif','EX001'))
    def test_time_exact_fresh_recap(self):
        slot={'slot_id':456,'exam_id':'EX001','slot_date':'2026-12-08','slot_time':'14:00'}
        with patch('src.agent.smart_booking_dialogue.chercher_creneaux',return_value={'status':'SLOTS_FOUND','slots':[slot]}) as search:
            a=self.turn('Non, je préfère 14 heures')
            self.assertIn('confirmez',a);self.assertEqual(search.call_args.kwargs['apres'],'14:00')
        m=self.d.memoire;self.assertEqual((m.booking_state,m.slot_id,m.time,m.patient_name),('AWAITING_CONFIRMATION',456,'14:00','Patient Fictif'))
    def test_time_unavailable_does_not_retain_old_slot(self):
        with patch('src.agent.smart_booking_dialogue.chercher_creneaux',side_effect=[{'status':'NO_SLOTS','slots':[]},{'status':'SLOTS_FOUND','slots':[{'slot_id':789,'exam_id':'EX001','slot_date':'2026-12-08','slot_time':'16:00'}]}]):
            self.assertIn('pas disponible',self.turn('Non, je préfère 14 heures'))
        self.assertIsNone(self.d.memoire.slot_id);self.assertEqual(self.d.memoire.booking_state,'EXAM_CONFIRMED')
    def test_exam_invalidates_old_exam(self):
        self.assertIn('Quel examen',self.turn('Non, ce n’est pas le bon examen'))
        m=self.d.memoire;self.assertIsNone(m.exam_id);self.assertIsNone(m.slot_id);self.assertEqual(m.booking_state,'IDLE');self.assertTrue(self.s['booking_clarification_pending']);self.assertEqual(m.patient_name,'Patient Fictif')
    def test_no_correction_for_confirmation_or_insult(self):
        for t in ['Oui je confirme','Non annulez','Ne corrigez pas mon nom','Vous avez mal compris mon nom mais vous êtes nul','Je me suis trompée et je ne peux plus respirer']:
            self.assertIsNone(correction_target(t),t)
    def test_explicit_abort_before_frustration(self):
        self.assertIn('Aucun nouveau rendez-vous',self.turn('Non, annulez'))
        self.pred.assert_not_called()
    def test_date_correction_followup_reuses_name(self):
        self.turn('Ce n’est pas la bonne date')
        slot={'slot_id':456,'exam_id':'EX001','slot_date':'2026-12-10','slot_time':'14:00'}
        self.pred.return_value={'frustration_detected':False,'frustration_score':0.1}
        from datetime import date
        with patch.object(self.d,'_today_tunis',return_value=date(2026,12,3)), patch('src.agent.smart_booking_dialogue.chercher_creneaux',return_value={'status':'SLOTS_FOUND','slots':[slot]}):
            self.assertIn('14 heures',self.turn('Jeudi 10 décembre 2026'))
            self.assertIn('confirmez',self.turn('Oui'))
        self.assertEqual((self.d.memoire.slot_id,self.d.memoire.patient_name,self.d.memoire.booking_state),(456,'Patient Fictif','AWAITING_CONFIRMATION'))
    def test_emergency_priority(self):
        self.sec.return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}
        self.assertIn('urgence',self.turn('Corriger mon nom'));self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')
    def test_real_frustration_during_field_choice(self):
        self.turn('Je me suis trompée');self.assertIn('secrétariat',self.turn('Vous êtes nul'));self.pred.assert_called_once();self.assertEqual(wp7.state(self.s)['phase'],'OFFERED')
    def test_existing_not_hijacked(self):
        self.s['_existing_v4']={'step':'NAME','operation':'read','reference':20}
        self.assertNotIn('redonner votre nom et prénom',self.turn('Je me suis trompée de nom'));self.assertEqual(self.d.memoire.slot_id,123)

if __name__=='__main__':unittest.main(verbosity=2)
