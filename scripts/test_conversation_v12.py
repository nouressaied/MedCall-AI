"""V12: real dialogue and planner; simulated calendar/models, no production DB writes."""
import os
import unittest
from datetime import date
from unittest.mock import Mock, patch
from scripts.test_conversation_v3 import dialogue, fake_slots, load_core, no_entities
from src.agent import wp7
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.conversation_v3 import new_booking_abandon, simple_calendar_reply
from src.agent.tool_executor import execute_booking_plan
from src.agent.wp6_contract import build_booking_contract, validate_contract
from src.audio.temporal_confirmation import confirmer_temporel

TODAY = date(2026, 12, 4)

class V12(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {'MEDCALL_BOOKING_FAST_PATH':'1','MEDCALL_CONVERSATION_V4':'1'}).start()
        patch.object(wp7,'log').start()
        patch('src.agent.conversation_memory.extraire_entites',side_effect=no_entities).start()
        patch('src.agent.booking_dialogue.extraire_entites',side_effect=no_entities).start()
        self.d = dialogue('EXAM_CONFIRMED')
        patch.object(self.d,'_today_tunis',return_value=TODAY).start()
        self.transport=Mock(side_effect=AssertionError('Unexpected LLM'))
        self.planner=CentralAgentPlanner(transport=self.transport)
        self.addCleanup(self.d.booking_function.assert_not_called)
        def search(exam_id, **kw):
            slots=fake_slots(exam_id,kw['date'],kw.get('limite',10))
            return {'status':'SLOTS_FOUND' if slots else 'NO_SLOTS','slots':slots}
        self.search=patch('src.agent.smart_booking_dialogue.chercher_creneaux',side_effect=search).start()

    def execute(self,t):
        plan=self.planner.plan(t,'NEW_APPOINTMENT',booking_state=self.d.memoire.booking_state,
            slots_available=len(self.d.creneaux_proposes),days_available=len(self.d._offered_days))
        self.assertEqual(plan.llm_calls,0,t)
        result,calls,trace=execute_booking_plan(plan,self.d,t)
        self.assertEqual(calls,0)
        self.assertTrue(validate_contract(build_booking_contract(plan,self.d,result,trace,calls)))
        self.transport.assert_not_called()
        return result

    def test_polite_week_day_and_hour(self):
        r=self.execute("Je veux la semaine prochaine si c'est possible")
        self.assertEqual(r['status'],'DAYS_PROPOSED')
        self.assertEqual(r['dates'],['2026-12-%02d'%i for i in range(7,13)])
        r=self.execute('Le troisième')
        self.assertEqual(r['status'],'SLOTS_PROPOSED')
        self.assertIn('mercredi 9 décembre',r['answer'])
        self.assertEqual(self.d.memoire.date,'2026-12-09')
        self.assertFalse(self.d._offered_days)
        r=self.execute("Le troisième, s'il vous plaît")
        self.assertEqual(r['status'],'PATIENT_NAME_REQUIRED')
        self.assertEqual(self.d.memoire.time,'14:00')
        self.assertEqual(self.d.memoire.booking_state,'SLOT_SELECTED')

    def test_sparse_days_and_invalid_rank(self):
        self.d._relative_exam_id='EX001'
        self.d._offered_days=(date(2026,12,7),date(2026,12,9))
        self.assertEqual(self.execute('Le troisième')['status'],'DATE_PREFERENCE_REQUIRED')
        self.search.assert_not_called()
        self.assertEqual(self.execute('Le deuxième')['status'],'SLOTS_PROPOSED')
        self.assertEqual(self.d.memoire.date,'2026-12-09')

    def test_no_ordinal_from_stale_exam(self):
        self.d._relative_exam_id='OTHER'
        self.d._offered_days=(date(2026,12,7),date(2026,12,8),date(2026,12,9))
        self.d._calendar_followup('Le troisième')
        self.assertFalse(self.d._offered_days)
        self.assertIsNone(self.d.memoire.date)

    def test_contextual_wp5(self):
        self.execute("Je veux la semaine prochaine si c'est possible")
        self.assertTrue(wp7.is_business_confirmation('Le troisième',{'booking':self.d}))
        self.assertFalse(wp7.is_business_confirmation('Le troisième ou le premier',{'booking':self.d}))
        self.assertFalse(simple_calendar_reply('La semaine prochaine mais vous êtes nul',0,6))
        self.assertFalse(simple_calendar_reply('Le troisième, je ne peux plus respirer',0,6))

    def test_abandon_before_frustration(self):
        for t in ("Finalement annulé ma demande. J'ai changé d'avis.","Finalement, annulez ma demande.","Je ne souhaite plus réserver"):
            d=dialogue('AWAITING_CONFIRMATION');d.memoire.slot_id=123
            s={'booking':d,'cancellation':None}
            pred=Mock(return_value={'frustration_detected':True,'frustration_score':.3172})
            core=load_core()['traiter_message']
            answer=wp7.turn(t,s,lambda text,session:confirmer_temporel(text,session,core,from_audio=True),pred,lambda _: {'status':'CONTINUE'})
            self.assertIn('Aucun nouveau rendez-vous',answer)
            self.assertEqual(s['booking'].memoire.booking_state,'IDLE')
            pred.assert_not_called();d.booking_function.assert_not_called()

    def test_abandon_ambiguity_and_existing_target(self):
        for t in ("J'ai changé d'avis",'Je ne veux pas annuler','Annulez mon rendez-vous déjà confirmé','Annulez ma demande ou déplacez mon rendez-vous'):
            self.assertFalse(new_booking_abandon(t),t)

    def test_emergency_before_abandon(self):
        s={'booking':dialogue('AWAITING_CONFIRMATION')}
        core=Mock();pred=Mock()
        reply=wp7.turn('Annulez ma demande, je ne peux plus respirer',s,core,pred,lambda _: {'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'})
        self.assertIn('urgence',reply);core.assert_not_called();pred.assert_not_called()

if __name__=='__main__': unittest.main(verbosity=2)
