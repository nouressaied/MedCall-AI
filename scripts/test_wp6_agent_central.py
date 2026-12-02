"""Tests hors SQLite, hors réseau. Exécuter python -m scripts.test_wp6_agent_central."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.decision_validator import valider_plan_lecture
from scripts.install_wp6_agent_central import patch_app


class Tests(unittest.TestCase):
    def test_agent_chooses_booking_step(self):
        p = CentralAgentPlanner(transport=lambda body: {'action':'SEARCH_SLOTS', 'constraints_hint':{'excluded_weekdays':[5]} }).plan(
            'Tous les jours sauf samedi', 'NEW_APPOINTMENT', booking_state='EXAM_CONFIRMED')
        self.assertEqual((p.action,p.llm_calls,p.valid), ('UPDATE_PREFERENCES',1,True))
        self.assertEqual(p.proposed_action, 'SEARCH_SLOTS')
        self.assertEqual(p.source, 'LLM_REALIGNED_TO_CONTEXT')
        self.assertEqual(p.constraints_hint['excluded_weekdays'],[5])

    def test_reject_unsafe_action(self):
        p = CentralAgentPlanner(transport=lambda _: {'action':'CREATE_APPOINTMENT'}).plan(
            'Réserver', 'NEW_APPOINTMENT', booking_state='EXAM_CONFIRMED')
        self.assertFalse(p.valid)
        self.assertEqual(p.action, 'SEARCH_SLOTS')

    def test_refuse_write(self):
        self.assertFalse(valider_plan_lecture({'action':'CANCEL_APPOINTMENT', 'can_write_sqlite':False})['authorized'])

    def test_no_llm_for_confirm(self):
        def fail(_): raise AssertionError('Ollama ne doit pas être appelé')
        p = CentralAgentPlanner(transport=fail).plan('oui je confirme', 'NEW_APPOINTMENT', booking_state='AWAITING_CONFIRMATION')
        self.assertEqual(p.llm_calls,0)

    def test_no_llm_wp4_rescue(self):
        p = CentralAgentPlanner(transport=lambda _: (_ for _ in ()).throw(AssertionError())).plan(
            'Je veux une IRN du genou gauche', 'NEW_APPOINTMENT')
        self.assertEqual(p.llm_calls,0)

    def test_existing_appointment(self):
        p = CentralAgentPlanner(enabled=False).plan('Je veux déplacer mon rendez-vous', 'EXISTING_APPOINTMENT')
        self.assertEqual(p.action, 'REQUEST_RESCHEDULE')

    def test_ollama_failure_counted_once(self):
        def unavailable(_): raise OSError('offline')
        p = CentralAgentPlanner(transport=unavailable).plan('Sauf samedi', 'NEW_APPOINTMENT', booking_state='EXAM_CONFIRMED')
        self.assertEqual(p.llm_calls,1)
        self.assertEqual(p.action,'UPDATE_PREFERENCES')

    def test_app_patch_idempotent(self):
        path = Path(__file__).resolve().parent.parent / 'app.py'
        if not path.exists():
            self.skipTest('app.py absent dans le ZIP (prévu : application utilisateur)')
        x=path.read_text(encoding='utf-8')
        y=patch_app(x)
        self.assertEqual(patch_app(y),y)


if __name__ == '__main__':
    unittest.main(verbosity=2)
