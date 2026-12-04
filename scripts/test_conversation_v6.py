"""V6 regressions on real dialogue and isolated application core; no patient DB."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from scripts.test_conversation_v3 import dialogue, load_core
from src.agent import wp7, existing_v4
from src.agent.conversation_v3 import name_correction, abandon
from src.audio.temporal_confirmation import confirmer_temporel

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        p=patch.object(wp7,'AUDIT',Path(tmp.name)/'audit.jsonl');p.start();self.addCleanup(p.stop)
        self.pred=Mock(return_value={'frustration_detected':True,'frustration_score':.95})
        self.sec=Mock(return_value={'status':'CONTINUE'})
        self.d=dialogue('AWAITING_CONFIRMATION')
        self.d.memoire.patient_name='Test Errone'
        self.d.memoire.slot_id=123
        self.d.memoire.date='2026-12-08';self.d.memoire.time='11:00'
        self.s={'booking':self.d,'cancellation':None}
        self.ns=load_core()
    def turn(self,t,s=None,core=None):
        return wp7.turn(t,self.s if s is None else s,core or self.ns['traiter_message'],self.pred,self.sec)
    def test_name_correction_preserves_slot(self):
        answer=self.turn('Non, en fait, vous avez mal interprété mon nom.')
        self.assertIn('nom et prénom',answer)
        m=self.d.memoire
        self.assertEqual((m.booking_state,m.patient_name,m.slot_id,m.exam_id,m.date,m.time),('SLOT_SELECTED',None,123,'EX001','2026-12-08','11:00'))
        self.d.booking_function.assert_not_called();self.pred.assert_not_called()
    def test_new_name_requires_fresh_confirmation(self):
        self.turn('Vous avez mal compris mon nom')
        with patch('src.agent.booking_dialogue.extraire_entites',return_value={}), patch('src.agent.conversation_memory.extraire_entites',return_value={}), patch('src.agent.booking_dialogue._date_preferee',return_value=None):
            result=self.d.repondre('Test Corrige')
        self.assertEqual(result['status'],'AWAITING_CONFIRMATION');self.assertIn('Test Corrige',result['answer'])
        self.d.booking_function.assert_not_called()
    def test_name_correction_after_offer(self):
        wp7.state(self.s)['phase']='OFFERED';self.s['_wp2_temporal_pending']={'text':'mardi'}
        self.turn('Non, vous avez mal transcrit mon nom',core=lambda t,s:confirmer_temporel(t,s,self.ns['traiter_message'],from_audio=True))
        self.assertEqual(wp7.state(self.s)['phase'],'ACTIVE');self.assertNotIn('_wp2_temporal_pending',self.s)
        self.assertIsNone(self.d.memoire.patient_name);self.d.booking_function.assert_not_called()
    def test_correction_does_not_swallow_emergency(self):
        self.sec.return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}
        self.assertIn('urgence',self.turn('Corriger mon nom'));self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')
        self.d.booking_function.assert_not_called()
    def test_correction_strict(self):
        for t in ['Oui je confirme','Vous avez mal compris mon nom mais vous êtes nul','Ne corrigez pas mon nom','Vous avez mal compris mon nom et je ne peux plus respirer']:
            self.assertFalse(name_correction(t),t)
    def test_abandon_after_consultation(self):
        s={existing_v4.KEY:{'step':'ACTION','operation':'read'}}
        self.assertIn('inchangé',self.turn('Non, non, oubliez.',s,existing_v4.handle));self.assertNotIn(existing_v4.KEY,s)
        self.pred.assert_not_called()
    def test_abandon_pending(self):
        self.assertIn('Aucun nouveau rendez-vous',self.turn('Non, non, oubliez.'));self.d.booking_function.assert_not_called()
    def test_no_reference_combined(self):
        s={existing_v4.KEY:{'step':'REF','operation':'read'}}
        self.assertIn('nom',self.turn('Sans numéro, je l’ai oublié.',s,existing_v4.handle));self.assertEqual(s[existing_v4.KEY]['step'],'NAME')
    def test_keyboard_request_is_not_a_name(self):
        s={existing_v4.KEY:{'step':'NAME','reference':20,'operation':'read'}}
        with patch.object(existing_v4,'rechercher') as lookup:
            self.assertIn('clavier',existing_v4.handle('Saisis au clavier',s));lookup.assert_not_called()
        self.assertEqual(s[existing_v4.KEY]['reference'],20)
    def test_keyboard_request_during_new_booking(self):
        self.d.memoire.booking_state='SLOT_SELECTED';self.d.memoire.patient_name=None
        self.assertTrue(wp7.is_business_confirmation('Saisir au clavier',self.s))
        self.assertIn('clavier',self.d.repondre('Saisir au clavier')['answer'])
        self.assertIsNone(self.d.memoire.patient_name);self.d.booking_function.assert_not_called()
    def test_keyboard_request_existing_business_context(self):
        self.assertTrue(wp7.is_business_confirmation('Saisir au clavier',{existing_v4.KEY:{'step':'NAME','reference':20}}))
    def test_transfer_message(self):
        answer=self.turn('Je veux parler à une secrétaire')
        self.assertIn('secrétariat',answer);self.assertNotIn('simulé',answer);self.assertNotIn('appel réel',answer)
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.assertEqual(self.s['_wp7_last_event']['event'],'TRANSFER_SIMULATED')
    def test_abandon_strict(self):
        self.assertFalse(abandon('Non, non, oubliez, je ne peux plus respirer'))

if __name__=='__main__':unittest.main(verbosity=2)
