"""V14: real booking dialogue and WP7, simulated calendar and models; no real DB."""
import ast
from pathlib import Path
from unittest.mock import Mock, patch
import unittest
from scripts.test_conversation_v3 import dialogue, load_core
from scripts.test_conversation_v12 import V12
from src.agent import wp7, preexam_safety as safety
from src.agent.conversation_v3 import new_booking_abandon, simple_calendar_reply
from src.audio.temporal_confirmation import confirmer_temporel

class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(wp7, 'log').start()
        self.d=dialogue('EXAM_TO_CONFIRM')
        self.s={'booking':self.d, '_preexam_enabled':True, 'cancellation':None}
        self.core=Mock(side_effect=self.business)
        self.pred=Mock(return_value={'frustration_detected':False,'frustration_score':.05})
        self.sec=Mock(return_value={'status':'CONTINUE'})

    def business(self,t,s):
        if self.d.memoire.booking_state=='EXAM_TO_CONFIRM':
            self.d.memoire.booking_state='EXAM_CONFIRMED'
            return 'Quel jour vous conviendrait ?'
        if self.d.memoire.booking_state=='AWAITING_CONFIRMATION':
            self.d.booking_function(1,'Patient Fictif')
        return 'BUSINESS'

    def turn(self,t):
        return wp7.turn(t,self.s,self.core,self.pred,self.sec)

    def open(self):
        self.assertIn('stimulateur cardiaque',self.turn('Oui'))
        self.assertTrue(safety.pending(self.s))

    def complete(self):
        self.open()
        self.assertIn('information de sécurité',self.turn('Non'))
        self.assertIn('Quel jour',self.turn('Non'))
        self.assertTrue(safety.passed(self.s))

    def test_irm_negative_then_continue(self):
        self.complete();self.core.assert_called_once()
        self.assertEqual(self.turn('Mercredi'),'BUSINESS')
        self.assertEqual(self.core.call_count,2)
        self.d.booking_function.assert_not_called()

    def test_scanner_question(self):
        self.d.memoire.exam_name='Scanner thoracique';self.d.memoire.modality='Scanner'
        self.assertIn('information de sécurité',self.turn('Oui'))
        self.assertIn('Quel jour',self.turn('Non'));self.assertTrue(safety.passed(self.s))

    def test_positive_and_mixed_and_uncertain(self):
        for reply in ['Oui','Oui mais je ne sais pas','Non mais je porte un stimulateur cardiaque','Je ne sais pas','Peut-être','Je préfère ne pas répondre','Mercredi','Non ? peut-être']:
            with self.subTest(reply=reply):
                self.d=dialogue('EXAM_TO_CONFIRM');self.s={'booking':self.d,'_preexam_enabled':True};self.core.reset_mock()
                self.open();self.turn(reply)
                self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.assertFalse(safety.passed(self.s))
                self.core.assert_called_once();self.d.booking_function.assert_not_called()

    def test_final_yes_cannot_bypass_missing_script(self):
        self.d.memoire.booking_state='AWAITING_CONFIRMATION'
        self.assertIn('stimulateur',self.turn('Oui je confirme'))
        self.core.assert_not_called();self.d.booking_function.assert_not_called()
        self.turn('Oui');self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_not_called()

    def test_abandon_priority_during_script(self):
        self.open();old=self.d
        self.core.side_effect=load_core()['traiter_message']
        self.assertIn('Aucun nouveau rendez-vous',self.turn("Finalement, j'ai changé d'avis. Annulez ma demande, s'il vous plaît."))
        self.assertFalse(safety.pending(self.s));old.booking_function.assert_not_called()
        self.assertEqual(self.s['booking'].memoire.booking_state,'IDLE')

    def test_new_exam_requires_new_script(self):
        self.complete()
        self.d.memoire.exam_id='EX002';self.d.memoire.exam_name='Scanner';self.d.memoire.modality='Scanner'
        self.assertFalse(safety.passed(self.s));self.assertIn('information de sécurité',self.turn('Mercredi'))
        self.core.assert_called_once()

    def test_same_exam_new_dialogue_requires_new_script(self):
        self.complete();self.d=dialogue('EXAM_CONFIRMED');self.s['booking']=self.d
        self.assertIn('stimulateur',self.turn('Mercredi'));self.core.assert_called_once()

    def test_audio_negative_confidence_and_original(self):
        self.open();self.s.update(_wp2_from_audio=True,_preexam_original_transcript='Non',_wp2_stt_words=[{'word':'Non.','probability':.95}])
        self.assertIn('information de sécurité',self.turn('Non'))
        self.s['_preexam_original_transcript']='Oui'
        self.turn('Non');self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')
        self.core.assert_called_once()

    def test_audio_low_confidence(self):
        self.open();self.s.update(_wp2_from_audio=True,_preexam_original_transcript='Non',_wp2_stt_words=[{'word':'non','probability':.5}])
        self.assertIn('pas bien entendu',self.turn('Non'))
        self.assertTrue(safety.pending(self.s));self.assertFalse(safety.passed(self.s))
        self.turn('Non');self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_called_once()

    def test_audio_failure_during_question(self):
        self.open();wp7.audio_failure(self.s);wp7.audio_failure(self.s)
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_called_once()

    def test_emergency_before_script(self):
        self.open();self.sec.return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}
        self.assertIn('urgence',self.turn('Je ne peux plus respirer'));self.core.assert_called_once()

    def test_explicit_human_before_script(self):
        self.open();self.turn('Je veux parler à un humain')
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED');self.core.assert_called_once()

    def test_existing_workflow_not_intercepted(self):
        self.s['_existing_v4']={'step':'REF'};self.d.memoire.booking_state='IDLE'
        self.assertEqual(self.turn('123'),'BUSINESS');self.assertFalse(safety.pending(self.s))

    def test_real_dialogue_final_write_only_after_script_and_recap(self):
        from scripts.test_conversation_v3 import no_entities
        self.core.side_effect=load_core()['traiter_message']
        with patch('src.agent.conversation_memory.extraire_entites',side_effect=no_entities), patch('src.agent.booking_dialogue.extraire_entites',side_effect=no_entities), patch('src.agent.booking_dialogue.verifier_disponibilite',return_value={'available':True,'slot':{'slot_id':1}}):
            self.open();self.turn('Non');self.turn('Non')
            self.d.memoire.select_slot(1,'2099-01-02','11:00')
            self.d.memoire.set_patient_name('Patient Fictif')
            self.d.memoire.request_booking_confirmation()
            self.d.booking_function=Mock(return_value={'success':True,'exam_id':'EX001','appointment_id':99})
            self.d.booking_function.assert_not_called()
            response=self.turn('Oui, je confirme mon rendez-vous')
            self.assertIn('confirmé',response)
            self.d.booking_function.assert_called_once_with(1,'Patient Fictif')
            self.assertFalse(safety.pending(self.s))

    def test_global_budget_blocks_second_attempt(self):
        from src.agent.llm_budget import llm_turn, guarded_urlopen, budget_snapshot, LLMBudgetExceeded
        with patch('src.agent.llm_budget.urllib.request.urlopen', return_value='OK') as http:
            with llm_turn():
                self.assertEqual(guarded_urlopen('WP4','http://localhost'), 'OK')
                with self.assertRaises(LLMBudgetExceeded):
                    guarded_urlopen('WP6','http://localhost')
                self.assertEqual(budget_snapshot()['calls'],1)
                self.assertEqual(budget_snapshot()['blocked'],1)
            http.assert_called_once()

    def test_real_session_enabled(self):
        tree=ast.parse((Path(__file__).resolve().parents[1]/'app.py').read_text(encoding='utf8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='nouvelle_session')
        ns={'nouveau_dialogue':lambda:self.d}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<app session>','exec'),ns)
        self.assertTrue(safety.enabled(ns[fn.name]()))

    def test_name_entry_not_exposed_during_safety(self):
        self.open();self.d.memoire.booking_state='SLOT_SELECTED'
        tree=ast.parse((Path(__file__).resolve().parents[1]/'react_api/main.py').read_text(encoding='utf8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='name_expected')
        ns={}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<api name field>','exec'),ns)
        self.assertFalse(ns[fn.name](self.s))

    def test_actual_app_boundary(self):
        # Compile the exact function without loading STT, neural models or database.
        tree=ast.parse((Path(__file__).resolve().parents[1]/'app.py').read_text(encoding='utf8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_repondre_booking_avec_trace')
        planner=Mock();ns={'_CENTRAL_WP6':planner}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<app boundary>','exec'),ns)
        self.d.memoire.booking_state='AWAITING_CONFIRMATION'
        result=ns[fn.name](self.d,'Oui je confirme',self.s)
        self.assertEqual(result['status'],'PREEXAM_SAFETY_REQUIRED');planner.plan.assert_not_called();self.d.booking_function.assert_not_called()

class Regression(V12):
    def test_new_natural_calendar(self):
        self.assertTrue(simple_calendar_reply("Je vais la semaine prochaine si c'est possible",0,0))
        self.execute("Je vais la semaine prochaine si c'est possible")
        self.assertEqual(self.execute('Le mercredi, parfait !')['status'],'SLOTS_PROPOSED')
        self.assertEqual(self.d.memoire.date,'2026-12-09')

    def test_confirmation_replay_stays_fast(self):
        self.execute("Je vais la semaine prochaine si c'est possible")
        s={'booking':self.d,'_wp2_stt_words':[{'word':'mercredi','probability':.5}]}
        def core(t,s):return self.execute(t)['answer']
        reply=confirmer_temporel('Le mercredi, parfait !',s,core,from_audio=True)
        self.assertIn('Vous avez bien dit mercredi',reply)
        reply=confirmer_temporel('Oui',s,core,from_audio=True)
        self.assertIn('mercredi 9 décembre',reply)

    def test_full_abandon(self):
        text="Finalement, j'ai changé d'avis. Annulez ma demande, s'il vous plaît."
        self.assertTrue(new_booking_abandon(text))
        self.assertFalse(new_booking_abandon("J'ai changé d'avis, annulez mon rendez-vous déjà confirmé"))
        self.assertFalse(new_booking_abandon("J'ai changé d'avis, n'annulez pas ma demande"))
        self.d.memoire.booking_state='AWAITING_CONFIRMATION'
        s={'booking':self.d,'cancellation':None}
        pred=Mock(return_value={'frustration_detected':True,'frustration_score':.9})
        self.assertIn('Aucun nouveau rendez-vous',wp7.turn(text,s,load_core()['traiter_message'],pred,lambda _: {'status':'CONTINUE'}))
        self.assertEqual(s['booking'].memoire.booking_state,'IDLE')

if __name__=='__main__':unittest.main(verbosity=2)
