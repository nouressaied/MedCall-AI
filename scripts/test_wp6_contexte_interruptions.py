"""Tests sans accès à SQLite, sans Ollama et sans audio.

Lancer: python -m scripts.test_wp6_contexte_interruptions
"""
import ast
from pathlib import Path
import unittest
from src.agent.context_guard import (
    classify_information_interruption, refers_to_previous_doctor,
    cannot_answer_clarification, clarification_response,
)


class ContextTests(unittest.TestCase):
    def test_documents_exam(self):
        self.assertEqual(classify_information_interruption('Quels documents faut-il apporter pour cet examen ?'), 'EXAM_INFO')

    def test_exam_preparation(self):
        self.assertEqual(classify_information_interruption('Faut-il être à jeun pour une IRM ?'), 'EXAM_INFO')

    def test_centre_opening(self):
        self.assertEqual(classify_information_interruption("Quels sont vos horaires d'ouverture ?"), 'GENERAL_INFO')

    def test_booking_hour_not_interruption(self):
        self.assertIsNone(classify_information_interruption('Je préfère vendredi à 15 heures'))

    def test_doctor_pronoun(self):
        self.assertTrue(refers_to_previous_doctor('Est-il disponible vendredi à 15 heures ?'))

    def test_no_doctor_pronoun(self):
        self.assertFalse(refers_to_previous_doctor('Je souhaite une IRM vendredi à 15 heures'))

    def test_unknown_clarification(self):
        self.assertTrue(cannot_answer_clarification('Je ne sais pas quelle région.'))
        self.assertTrue(cannot_answer_clarification('Je vous ai déjà dit que je ne sais pas !'))

    def test_no_repetition(self):
        first = clarification_response('Je ne sais pas', 0)
        second = clarification_response('Je vous ai déjà dit que je ne sais pas !', 1)
        self.assertNotEqual(first, second)
        self.assertNotIn('Quelle région anatomique est concernée ?', second)
        self.assertIn('secrétariat', second)

    def test_no_hallucinated_exam(self):
        self.assertNotIn('scanner', clarification_response('je ne sais pas', 2).lower())

    def test_app_integration_structure(self):
        # Vérifie les branches dans app.py sans l'importer (évite les modèles lourds).
        app = Path(__file__).resolve().parents[1] / 'app.py'
        code = app.read_text(encoding='utf-8')
        ast.parse(code)
        for token in ('[CONTEXTE MEDECIN]', '[WP6 CLARIFICATION]',
                      'classify_information_interruption(texte)',
                      'session["last_doctor_name"] = medecin["full_name"]'):
            self.assertIn(token, code)


if __name__ == '__main__':
    unittest.main(verbosity=2)
