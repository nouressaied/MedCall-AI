import unittest, os
from unittest.mock import Mock, patch
from datetime import date
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.conversation_v3 import simple_calendar_reply, week_preference, compact_days
from src.agent.confirmation import decision_confirmation
from src.agent import wp7
from scripts.test_conversation_v3 import dialogue

class V11(unittest.TestCase):
    def test_fast_calendar(self):
        for text in ('Tu veux la semaine prochaine','Je voudrais venir la semaine prochaine','Vendredi 11 décembre','Le troisième','Je veux l’après-midi','Mardi prochain à 11h'):
            transport=Mock(side_effect=AssertionError('Unexpected LLM'))
            with patch.dict(os.environ,{'MEDCALL_BOOKING_FAST_PATH':'1'}):
                plan=CentralAgentPlanner(transport=transport).plan(text,'NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED',slots_available=4)
            self.assertEqual(plan.llm_calls,0,text);transport.assert_not_called()
            self.assertFalse(plan.as_dict()['can_write_sqlite'])
    def test_mixed_not_fast(self):
        for text in ('La semaine prochaine mais vous êtes nul','Je ne veux pas vendredi','Le troisième ou le premier','Je veux parler au secrétariat'):
            self.assertFalse(simple_calendar_reply(text,4),text)
    def test_week_context(self):
        d=dialogue('EXAM_CONFIRMED')
        self.assertTrue(week_preference('Tu veux la semaine prochaine'))
        self.assertTrue(wp7.is_business_confirmation('Tu veux la semaine prochaine',{'booking':d}))
        with patch.dict(os.environ,{'MEDCALL_CONVERSATION_V4':'1'}),patch.object(d,'_rechercher',return_value={'status':'DAYS_PROPOSED'}):
            d.repondre('Tu veux la semaine prochaine')
        self.assertEqual(d.preferences.week_scope,'NEXT_WEEK')
    def test_transfer_refusal(self):
        for t in ('No','Non je veux continuer avec toi','Je préfère continuer avec vous'):
            self.assertEqual(decision_confirmation(t,'transfer'),'NO')
            self.assertNotEqual(decision_confirmation(t,'booking'),'YES')
    def test_resume(self):
        d=dialogue('EXAM_CONFIRMED'); s={'booking':d};wp7.state(s)['phase']='OFFERED';core=Mock()
        with patch.object(wp7,'log'):
            answer=wp7.turn('Non je veux continuer avec toi',s,core,Mock(),lambda _: {'status':'CONTINUE'})
        self.assertIn('réservation',answer);self.assertEqual(wp7.state(s)['phase'],'ACTIVE');self.assertIs(s['booking'],d);core.assert_not_called()
    def test_false_positive_calendar(self):
        d=dialogue('EXAM_CONFIRMED'); s={'booking':d}
        core=Mock(return_value='Disponibilités proposées')
        predictor=Mock(return_value={'frustration_detected':True,'frustration_score':.5601})
        with patch.object(wp7,'log'):
            result=wp7.turn('Tu veux la semaine prochaine',s,core,predictor,lambda _: {'status':'CONTINUE'})
        self.assertEqual(result,'Disponibilités proposées')
        core.assert_called_once_with('Tu veux la semaine prochaine',s)
        self.assertTrue(s['_wp5_last']['contextual_override'])
        self.assertEqual(wp7.state(s)['phase'],'ACTIVE')
    def test_safety_still_first(self):
        s={'booking':dialogue('EXAM_CONFIRMED')}; core=Mock();predictor=Mock()
        with patch.object(wp7,'log'):
            reply=wp7.turn('La semaine prochaine, je ne peux plus respirer',s,core,predictor,lambda _: {'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'})
        self.assertIn('urgence',reply);core.assert_not_called();predictor.assert_not_called()
    def test_frustration_not_hidden(self):
        s={'booking':dialogue('EXAM_CONFIRMED')}; core=Mock()
        with patch.object(wp7,'log'):
            wp7.turn('Vous êtes nul, je veux la semaine prochaine',s,core,lambda _: {'frustration_detected':True,'frustration_score':.9},lambda _: {'status':'CONTINUE'})
        self.assertEqual(wp7.state(s)['phase'],'OFFERED');core.assert_not_called()
    def test_days(self):
        days=[date(2026,12,i) for i in range(7,13)]
        self.assertEqual(compact_days(days),'du lundi 7 au samedi 12 décembre 2026')
        self.assertNotIn(' au ',compact_days([days[0],days[2],days[4]]))

if __name__=='__main__': unittest.main(verbosity=2)
