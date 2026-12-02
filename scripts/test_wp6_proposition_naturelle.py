"""Tests isolés (aucune connexion SQLite, aucune réservation)."""
import sys
import types
import unittest
from unittest.mock import patch

from src.agent.smart_booking_dialogue import SmartBookingDialogue


class FakeMemoire:
    exam_id = 'EX_TEST'
    slot_id = None
    date = None
    time = None
    booking_state = 'EXAM_CONFIRMED'
    def select_slot(self, slot_id, date, time):
        self.slot_id = slot_id
        self.date = date
        self.time = time
        self.booking_state = 'SLOT_SELECTED'


def slot(i, time):
    return {'slot_id': i, 'slot_date': '2026-11-20', 'slot_time': time}


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = SmartBookingDialogue()
        self.d.memoire = FakeMemoire()
        self.d.preferences.week_scope = 'REMAINING_WEEK'

    def test_un_seul_creneau(self):
        with patch('src.agent.smart_booking_dialogue.chercher_creneaux', return_value={'status':'SLOTS_FOUND', 'slots':[slot(1,'16:00')]}):
            result = self.d._rechercher()
        self.assertIn('un seul créneau', result['answer'])
        self.assertIn('16 heures', result['answer'])
        self.assertNotIn('deuxième', result['answer'])
        self.assertNotIn('premier', result['answer'])

    def test_oui_choisit_sans_reserver(self):
        self.d.creneaux_proposes = [slot(1, '16:00')]
        result = self.d.repondre('Oui, cet horaire me convient')
        self.assertEqual(result['status'], 'PATIENT_NAME_REQUIRED')
        self.d = SmartBookingDialogue()
        self.d.memoire = FakeMemoire()
        self.d.creneaux_proposes = [slot(1, '16:00')]
        result = self.d.repondre('oui')
        self.assertEqual(result['status'], 'PATIENT_NAME_REQUIRED')
        self.assertEqual(self.d.memoire.slot_id, 1)

    def test_deux_options(self):
        with patch('src.agent.smart_booking_dialogue.chercher_creneaux', return_value={'status':'SLOTS_FOUND', 'slots':[slot(1,'14:00'),slot(2,'16:00')]}):
            result = self.d._rechercher()
        self.assertIn('deux créneaux', result['answer'])
        self.assertIn('premier ou le deuxième', result['answer'])

    def test_trois_options(self):
        with patch('src.agent.smart_booking_dialogue.chercher_creneaux', return_value={'status':'SLOTS_FOUND', 'slots':[slot(1,'09:00'),slot(2,'14:00'),slot(3,'16:00')]}):
            result = self.d._rechercher()
        self.assertIn('troisième', result['answer'])


if __name__ == '__main__':
    unittest.main()
