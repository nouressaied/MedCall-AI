"""Tests V5: models mocked; transaction regression tests are in V4."""
import ast
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from scripts.test_conversation_v3 import dialogue, load_core
from src.agent import wp7, existing_v4
from src.agent.booking_dialogue import _nom_reservation
from src.agent.conversation_v3 import abandon
from src.audio.temporal_confirmation import confirmer_temporel

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        p=patch.object(wp7,'AUDIT',Path(tmp.name)/'audit.jsonl');p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'MEDCALL_CONVERSATION_V4':'1'});p.start();self.addCleanup(p.stop)
        self.pred=Mock(return_value={'frustration_detected':True,'frustration_score':.95})
        self.sec=Mock(return_value={'status':'CONTINUE'})
    def turn(self,text,s,core): return wp7.turn(text,s,core,self.pred,self.sec)
    def test_abandon_active_pending_with_frustration(self):
        ns=load_core();d=dialogue('SLOT_SELECTED');s={'booking':d,'cancellation':None}
        ans=self.turn('Oubliez, j’ai annulé.',s,ns['traiter_message']);self.assertIn('Aucun nouveau rendez-vous',ans);self.assertEqual(s['booking'].memoire.booking_state,'IDLE');d.booking_function.assert_not_called();self.pred.assert_not_called()
    def test_abandon_even_after_transfer_offer(self):
        ns=load_core();d=dialogue('SLOT_SELECTED');s={'booking':d,'cancellation':None,'_wp2_temporal_pending':{'text':'mardi'}};wp7.state(s)['phase']='OFFERED'
        ans=self.turn('Non, non, je vous dis d’annuler.',s,lambda t,x:confirmer_temporel(t,x,ns['traiter_message'],from_audio=True));self.assertIn('Aucun nouveau rendez-vous',ans);self.assertEqual(wp7.state(s)['phase'],'ACTIVE');self.assertNotIn('_wp2_temporal_pending',s);d.booking_function.assert_not_called()
    def test_abandon_existing(self):
        s={existing_v4.KEY:{'step':'CONFIRM_MOVE','operation':'move'}}
        with patch.object(existing_v4,'deplacer') as move:
            self.assertIn('inchangé',self.turn('J’ai annulé.',s,existing_v4.handle));move.assert_not_called()
        self.assertNotIn(existing_v4.KEY,s)
    def test_abandon_never_matches_mixed_emergency_or_negation(self):
        for t in ['Oubliez, je ne peux plus respirer','Je ne veux pas annuler','Oubliez mais annulez mon rendez-vous confirmé']:
            self.assertFalse(abandon(t),t)
    def test_security_before_abandon(self):
        s={'booking':dialogue('SLOT_SELECTED')};core=Mock();self.sec.return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}
        self.assertIn('urgence',self.turn('Oubliez',s,core));core.assert_not_called()
    def test_no_abandon_of_confirmed_booking_via_override(self):
        s={'booking':dialogue('CONFIRMED')};core=Mock();self.turn('Oubliez, j’ai annulé',s,core);core.assert_not_called();self.assertEqual(wp7.state(s)['phase'],'OFFERED')
    def test_no_reference_variants(self):
        for t in ['J’ai oublié mon numéro','J’ai oublié les numéros','Je ne m’en souviens plus','Je ne l’ai pas','Sans numéro']:
            s={};existing_v4.handle('Je veux déplacer mon rendez-vous',s);self.assertIn('nom',self.turn(t,s,existing_v4.handle));self.assertEqual(s[existing_v4.KEY]['step'],'NAME');self.assertNotIn('reference',s[existing_v4.KEY])
    def test_failed_name_keeps_ref_then_correct_name(self):
        row={'appointment_id':20,'patient_name':'Test Fictif','slot_id':1,'exam_id':'EX001','slot_date':'2026-12-08','slot_time':'11:00'}
        s={};existing_v4.handle('Je veux déplacer mon rendez-vous',s);existing_v4.handle('20',s)
        with patch.object(existing_v4,'rechercher',side_effect=[[],[row]]) as lookup, patch.object(existing_v4,'exam_label',return_value='IRM fictive'),patch.object(existing_v4,'deplacer') as move:
            self.assertIn('pas de correspondance',existing_v4.handle('Test Autre',s));self.assertEqual(s[existing_v4.KEY]['step'],'NAME');self.assertEqual(s[existing_v4.KEY]['reference'],20);self.assertNotIn('original',s[existing_v4.KEY]);self.assertNotIn('Test Fictif',existing_v4.handle('Test Fictif',s));self.assertEqual(lookup.call_args.kwargs,{'reference':20});self.assertEqual(s[existing_v4.KEY]['step'],'NEW_DATE');move.assert_not_called()
    def test_change_reference_or_date(self):
        s={existing_v4.KEY:{'step':'NAME','reference':20,'operation':'move'}}
        self.turn('Changer le numéro',s,existing_v4.handle);self.assertEqual(s[existing_v4.KEY]['step'],'REF');self.assertNotIn('reference',s[existing_v4.KEY]);existing_v4.handle('21',s);self.turn('Rechercher par date',s,existing_v4.handle);self.assertEqual(s[existing_v4.KEY]['step'],'NAME');self.assertNotIn('reference',s[existing_v4.KEY])
    def test_typed_name_context_only(self):
        s={existing_v4.KEY:{'step':'NAME','reference':20,'operation':'move'},'_wp7_typed_name':True};core=Mock(return_value='Réponse')
        self.turn('Test Fictif',s,core);core.assert_called_once();self.assertEqual(wp7.state(s)['phase'],'ACTIVE')
        self.assertFalse(wp7.is_business_confirmation('Vous êtes nul',s));s[existing_v4.KEY]['step']='REF';self.assertFalse(wp7.is_business_confirmation('Test Fictif',s))
    def test_invalid_name(self):
        for t in ['Au nom de…','IRM scanner radiographie échographie','Je suis frustré','Je veux annuler']:
            self.assertIsNone(_nom_reservation(t),t)
        self.assertEqual(_nom_reservation('Test Fictif'),'Test Fictif')
    def test_name_stage_api_hint(self):
        tree=ast.parse(Path('react_api/main.py').read_text(encoding='utf8'));fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='name_expected');ns={};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<api>','exec'),ns);f=ns['name_expected']
        self.assertTrue(f({existing_v4.KEY:{'step':'NAME'}}));self.assertTrue(f({'booking':dialogue('SLOT_SELECTED')}));self.assertFalse(f({'booking':dialogue('AWAITING_CONFIRMATION')}));self.assertFalse(f({existing_v4.KEY:{'step':'NAME'},'_wp7':{'phase':'OFFERED'}}))

    def test_api_typed_name_is_scoped(self):
        from threading import RLock
        from time import perf_counter
        tree=ast.parse(Path('react_api/main.py').read_text(encoding='utf8'))
        fns=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {'name_expected','turn'}]
        for n in fns:
            n.decorator_list=[]
            for arg in n.args.args: arg.annotation=None
        class HTTPError(Exception):
            def __init__(self,status_code,detail):self.status_code=status_code;super().__init__(detail)
        s={'booking':dialogue('IDLE'),existing_v4.KEY:{'step':'NAME'}}
        c=SimpleNamespace(closed=False,state=s,drafts={})
        def core(text,session):
            self.assertTrue(session.get('_wp7_typed_name'));return 'Réponse'
        ns={'LOCK':RLock(),'perf_counter':perf_counter,'lookup':lambda _:c,'HTTPException':HTTPError,'core':SimpleNamespace(traiter_message=core),'safe':lambda d:d,'reply':lambda c,t:'test'}
        exec(compile(ast.fix_missing_locations(ast.Module(body=fns,type_ignores=[])),'<api-turn>','exec'),ns)
        result=ns['turn']('test',SimpleNamespace(text='Test Fictif',draft_id=None,name_entry=True))
        self.assertTrue(result['trace']['name_expected']);self.assertNotIn('_wp7_typed_name',s)
        s[existing_v4.KEY]['step']='CONFIRM_MOVE'
        with self.assertRaises(HTTPError) as e:ns['turn']('test',SimpleNamespace(text='Oui je confirme',draft_id=None,name_entry=True))
        self.assertEqual(e.exception.status_code,400);self.assertNotIn('_wp7_typed_name',s)

if __name__=='__main__':unittest.main(verbosity=2)
