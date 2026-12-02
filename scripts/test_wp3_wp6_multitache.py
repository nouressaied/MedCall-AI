"""Vérification isolée WP3+WP6, sans modèles, réseau ni SQLite."""
from __future__ import annotations
import unittest
from unittest.mock import patch

from src.qualification.appointment_router import qualifier_demande
from src.agent.orchestrator import MedCallOrchestrator


DOCS = "Quels documents faut-il apporter pour un scanner et quels sont les horaires du centre ?"
DOCTOR = "Quels sont les horaires du docteur Karim Mansour et comment se déroule une IRM du genou ?"


class TestRouting(unittest.TestCase):
    def test_documents_plus_horaires(self):
        self.assertEqual(qualifier_demande(DOCS, "CHECK_AVAILABILITY")["route"], "GENERAL_INFORMATION")

    def test_doctor_plus_exam(self):
        self.assertEqual(qualifier_demande(DOCTOR, "CHECK_AVAILABILITY")["route"], "GENERAL_INFORMATION")

    def test_single_exam_booking(self):
        self.assertEqual(qualifier_demande("Je voudrais réserver une IRN du genou gauche.", "BOOK_APPOINTMENT")["route"], "NEW_APPOINTMENT")

    def test_real_availability(self):
        self.assertEqual(qualifier_demande("Je cherche un créneau pour une IRM du genou.", "CHECK_AVAILABILITY")["route"], "NEW_APPOINTMENT")

    def test_existing(self):
        self.assertEqual(qualifier_demande("Je dois reporter mon scanner prévu demain.", "BOOK_APPOINTMENT")["route"], "EXISTING_APPOINTMENT")

    def test_out_of_scope(self):
        self.assertEqual(qualifier_demande("Je voudrais réserver une table au restaurant.", "BOOK_APPOINTMENT")["route"], "HUMAN_TRANSFER")


class TestMultiTool(unittest.TestCase):
    def test_two_distinct_rag_tools(self):
        a = MedCallOrchestrator(use_ollama=False)

        question = (
            "Comment se deroule une IRM du genou "
            "et quels sont les horaires du centre ?"
        )

        p = a.planifier(
            question,
            "GENERAL_INFORMATION",
            "EXAM_INFO"
        )

        self.assertEqual(
            [s[0] for s in p.steps],
            ["EXAM_RAG", "GENERAL_RAG"]
        )

        self.assertEqual(p.llm_calls, 0)

        def fake_context(plan, question, session=None):
            return {
                "handled": True,
                "tool": plan.tool,
                "answer": "Resultat : " + plan.tool,
                "context": "",
                "status": "SUCCESS",
                "details": {}
            }

        with patch.object(
            a,
            "_collecter_contexte",
            side_effect=fake_context
        ) as mock:
            r = a.executer(p, question, {})

        self.assertEqual(mock.call_count, 2)

        tools = [
            call.args[0].tool
            for call in mock.call_args_list
        ]

        self.assertEqual(
            tools,
            ["EXAM_RAG", "GENERAL_RAG"]
        )

        self.assertTrue(r["handled"])
        self.assertIn("EXAM_RAG", r["answer"])
        self.assertIn("GENERAL_RAG", r["answer"])

    # MEDCALL_WP3_DOCUMENT_TEST_V2
    def test_admin_documents_plus_hours(self):
        a = MedCallOrchestrator(use_ollama=False)

        p = a.planifier(
            DOCS,
            "GENERAL_INFORMATION",
            "GENERAL_INFO"
        )

        self.assertEqual(
            [s[0] for s in p.steps],
            ["GENERAL_RAG", "GENERAL_RAG"]
        )

        self.assertEqual(p.llm_calls, 0)

    def test_h019_admin_documents(self):
        a = MedCallOrchestrator(use_ollama=False)

        question = (
            "Quel document dois-je apporter "
            "le jour de mon rendez-vous ?"
        )

        qualification = qualifier_demande(
            question, "BOOK_APPOINTMENT"
        )

        self.assertEqual(
            qualification["route"],
            "GENERAL_INFORMATION"
        )

        p = a.planifier(
            question,
            qualification["route"],
            "GENERAL_INFO"
        )

        self.assertEqual(p.tool, "GENERAL_RAG")
        self.assertEqual(p.llm_calls, 0)

    def test_doctor_schedule_plus_exam(self):
        called=[]
        def doctor_handler(q,session=None):
            called.append(q)
            return "Dr Karim Mansour : lundi au vendredi, 13 h à 18 h"
        a=MedCallOrchestrator(use_ollama=False,doctor_handler=doctor_handler)
        p=a.planifier(DOCTOR,"GENERAL_INFORMATION","CHECK_AVAILABILITY")
        self.assertEqual([s[0] for s in p.steps],["DOCTOR_AVAILABILITY","EXAM_RAG"])
        # Simuler uniquement le RAG; tester le vrai rappel du gestionnaire médecin.
        original=a._executer_un_outil
        def fake_except_doctor(plan, question, session=None):
            if plan.tool=="DOCTOR_AVAILABILITY":
                return original(plan,question,session)
            return {"handled":True,"tool":plan.tool,"answer":"Le patient reste immobile."}
        with patch.object(a,"_executer_un_outil",side_effect=fake_except_doctor):
            r=a.executer(p,DOCTOR,{})
        self.assertEqual(len(called),1)
        self.assertIn("13 h",r["answer"])
        self.assertIn("immobile",r["answer"])
        self.assertEqual(p.llm_calls,0)

    def test_one_ollama_even_with_two_tools(self):
        a=MedCallOrchestrator(use_ollama=True)
        response={"tool":"GENERAL_RAG","action":"CONSULT_INFORMATION","entities":{},"sentiment":"NEUTRAL"}
        with patch("urllib.request.urlopen") as urlopen:
            from io import BytesIO
            import json
            urlopen.return_value.__enter__.return_value=BytesIO(json.dumps({"message":{"content":json.dumps(response)}}).encode())
            p=a.planifier(DOCS,"GENERAL_INFORMATION","CHECK_AVAILABILITY")
        self.assertEqual(urlopen.call_count,1)
        self.assertEqual(p.llm_calls,1)
        self.assertEqual(len(p.steps),2)

    def test_protected_route_doesnt_call_llm(self):
        a=MedCallOrchestrator(use_ollama=True)
        with patch("urllib.request.urlopen") as urlopen:
            p=a.planifier("Je veux réserver une IRN du genou gauche","NEW_APPOINTMENT","BOOK_APPOINTMENT")
        urlopen.assert_not_called()
        self.assertEqual(p.tool,"BOOKING_DIALOGUE")
        self.assertEqual(p.llm_calls,0)


if __name__=='__main__':
    unittest.main(verbosity=2)
