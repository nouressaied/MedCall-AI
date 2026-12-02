"""Tests isolés: pas de connexion au calendrier, pas d'appel Ollama réel."""
import sys, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# calendar_tools.py dépend du projet entier: remplacer uniquement pendant ce test
fake_calendar = types.ModuleType('src.agent.calendar_tools')
fake_calendar.chercher_creneaux = lambda *a, **kw: {'status':'SLOTS_FOUND', 'slots': []}
sys.modules['src.agent.calendar_tools'] = fake_calendar
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.tool_executor import execute_booking_plan
from src.agent.decision_validator import valider_execution_booking

class Memo:
    def __init__(self, state): self.booking_state=state
class Dialogue:
    def __init__(self,state, status):
        self.memoire=Memo(state); self.status=status; self.called=0
    def repondre(self,txt):
        self.called+=1
        return {'status':self.status, 'answer':'réponse simulée'}

class Checks(unittest.TestCase):
    def setUp(self):
        self.planner=CentralAgentPlanner(transport=lambda _: {'action':'ASK_SLOT_SELECTION','constraints_hint':{'excluded_weekdays':[5]}},enabled=True)
    def test_slot_selected_turn(self):
        p=self.planner.plan('Le premier me convient','NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED',slots_available=3)
        self.assertEqual(p.action,'ASK_SLOT_SELECTION')
    def test_no_slots_cannot_choose(self):
        p=self.planner.plan('Le premier me convient','NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED',slots_available=0)
        self.assertEqual(p.action,'SEARCH_SLOTS')
    def test_realignment_for_date_preferences(self):
        p=self.planner.plan('Sauf samedi après 15 h','NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED')
        self.assertEqual(p.action,'UPDATE_PREFERENCES')
        self.assertEqual(p.source,'LLM_REALIGNED_TO_CONTEXT')
    def test_followup_action_from_result(self):
        p=self.planner.plan('Le premier me convient','NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED',slots_available=3)
        d=Dialogue('EXAM_CONFIRMED','PATIENT_NAME_REQUIRED')
        result,calls,trace=execute_booking_plan(p,d,'Le premier me convient')
        self.assertEqual(trace['observed_next_action'],'ASK_PATIENT_NAME')
        self.assertEqual(d.called,1)
        self.assertEqual(calls,0)
    def test_confirmation_no_llm(self):
        p=self.planner.plan('Oui je confirme','NEW_APPOINTMENT',booking_state='AWAITING_CONFIRMATION')
        self.assertEqual(p.llm_calls,0)
    def test_wp4_fallback_only_no_llm(self):
        p=self.planner.plan('oui','NEW_APPOINTMENT',booking_state='EXAM_TO_CONFIRM')
        d=Dialogue('EXAM_TO_CONFIRM','DATE_PREFERENCE_REQUIRED')
        r,c,t=execute_booking_plan(p,d,'oui',fallback=lambda d,x: ({'status':'DATE_PREFERENCE_REQUIRED','answer':'ok'},0))
        self.assertEqual(d.called,0)
    def test_mutation_rejected(self):
        self.assertFalse(valider_execution_booking({'route':'NEW_APPOINTMENT','action':'CREATE_APPOINTMENT','can_write_sqlite':False},'EXAM_CONFIRMED')['authorized'])
    def test_invalid_transition_rejected(self):
        self.assertFalse(valider_execution_booking({'route':'NEW_APPOINTMENT','action':'REQUEST_FINAL_CONFIRMATION','can_write_sqlite':False},'IDLE')['authorized'])
    def test_llm_attempt_at_most_one(self):
        p=self.planner.plan('vendredi','NEW_APPOINTMENT',booking_state='EXAM_CONFIRMED')
        self.assertEqual(p.llm_calls,1)
    def test_doctor_routing_preserved(self):
        p=self.planner.plan('Quels sont les horaires du centre ?','GENERAL_INFORMATION',call_llm=False)
        self.assertEqual(p.action,'QUERY_RAG')
if __name__ == '__main__': unittest.main(verbosity=2)
