"""Tests sans DB : refus de créneaux et fallback du planificateur WP6."""
import ast
import pathlib
import re
import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_refusal_methods():
    code = (ROOT / 'src/agent/smart_booking_dialogue.py').read_text(encoding='utf-8')
    tree = ast.parse(code)
    cls = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == 'SmartBookingDialogue')
    methods = [x for x in cls.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name in {'_refus_global_creneaux','_repartir_apres_refus','_clear_relative_calendar'}]
    # Isoler le comportement concerné : pas de chargement de la DB ou de Whisper.
    newcls = ast.ClassDef(name='RefusOnly', bases=[], keywords=[], body=methods, decorator_list=[])
    mod = ast.fix_missing_locations(ast.Module(body=[newcls], type_ignores=[]))
    space = {'re': re, '_norm': lambda s: s.lower().replace('é','e').replace('è','e').replace('ê','e'), 'CalendarPreferences': lambda: SimpleNamespace(active=False)}
    exec(compile(mod, '<refus-only>', 'exec'), space)
    return space['RefusOnly']


class RefusTests(unittest.TestCase):
    def test_refus_formulations(self):
        cls = load_refusal_methods()
        for text in ('Aucun de ces créneaux ne me convient.', 'Aucun ne me convient', 'Pas ces horaires', 'Je préfère une autre date'):
            with self.subTest(text=text): self.assertTrue(cls._refus_global_creneaux(text))

    def test_choix_valide_non_refuse(self):
        cls = load_refusal_methods()
        for text in ('Le deuxième', 'Oui cet horaire me convient', 'Vendredi après 15 heures'):
            with self.subTest(text=text): self.assertFalse(cls._refus_global_creneaux(text))

    def test_ne_modifie_pas_examen_ni_db(self):
        cls = load_refusal_methods()
        obj = cls()
        mem = SimpleNamespace(booking_state='EXAM_CONFIRMED',exam_id='EX002',exam_name='IRM du genou gauche',slot_id=None,date='2026-11-20',time='16:00')
        obj.memoire = mem
        obj.creneaux_proposes = [{'slot_id':12}]
        obj.preferences = SimpleNamespace(week_scope='REMAINING_WEEK')
        obj._rep = lambda status, answer: {'status':status,'answer':answer}
        obj._relative_window = ('2026-11-20', '2026-11-21')
        obj._relative_anchor = '2026-11-20'
        obj._relative_exam_id = 'EX002'
        obj._offered_days = ('2026-11-20',)
        obj._last_shown_days = ('2026-11-20',)
        obj._last_no_slots_date = '2026-11-19'
        out = obj._repartir_apres_refus()
        self.assertEqual(out['status'],'DATE_PREFERENCE_REQUIRED')
        self.assertEqual(mem.exam_id,'EX002')
        self.assertIsNone(mem.date)
        self.assertIsNone(mem.time)
        self.assertEqual(obj.creneaux_proposes,[])
        self.assertIsNone(mem.slot_id)
        self.assertEqual(mem.booking_state, 'EXAM_CONFIRMED')
        self.assertEqual(mem.exam_name, 'IRM du genou gauche')
        self.assertFalse(obj.preferences.active)
        self.assertIsNone(obj._relative_window)
        self.assertIsNone(obj._relative_anchor)
        self.assertIsNone(obj._relative_exam_id)
        self.assertEqual(obj._offered_days, ())
        self.assertEqual(obj._last_shown_days, ())
        self.assertIsNone(obj._last_no_slots_date)


if __name__ == '__main__': unittest.main(verbosity=2)
