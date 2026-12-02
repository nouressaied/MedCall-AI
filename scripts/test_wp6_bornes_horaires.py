"""Tests de régression sans SQLite ni écriture de rendez-vous."""
import sys
import types
from dataclasses import dataclass, field
from unittest.mock import patch

if 'src.storage' not in sys.modules:
    mod = types.ModuleType('src.storage'); mod.__path__ = []
    sys.modules['src.storage'] = mod
av = types.ModuleType('src.storage.availability')
av.rechercher_creneaux_par_date = lambda *args, **kwargs: []
sys.modules['src.storage.availability'] = av

bd = types.ModuleType('src.agent.booking_dialogue')
@dataclass
class Memo:
    booking_state: str = 'IDLE'
    exam_id: str | None = 'EX001'
    date: str | None = '2099-01-02'
    time: str | None = None
@dataclass
class FakeDialogue:
    memoire: Memo = field(default_factory=Memo)
    creneaux_proposes: list = field(default_factory=list)
    def _rep(self, status, answer, **extras):
        return {'status': status, 'answer': answer, **extras}
    def repondre(self, texte):
        # Simuler la mauvaise extraction de l'heure dans le dialogue historique.
        if self.memoire.booking_state == 'IDLE':
            self.memoire.time = '15:00'
            self.memoire.booking_state = 'EXAM_TO_CONFIRM'
            return self._rep('EXAM_TO_CONFIRM', 'Confirmez votre examen.')
        if texte == 'oui':
            self.memoire.booking_state = 'EXAM_CONFIRMED'
            return self._rechercher()
        return self._rep('OTHER', '?')
    def _rechercher(self):
        return self._rep('LEGACY', '')
bd.BookingDialogue = FakeDialogue
bd._date_orale = lambda d: d
bd._heure_orale = lambda h: h
bd._date_preferee = lambda t: '2099-01-02'
sys.modules['src.agent.booking_dialogue'] = bd

from src.agent.conversation_state import CalendarPreferences
from src.agent.calendar_tools import chercher_creneaux
from src.agent.smart_booking_dialogue import SmartBookingDialogue

p = CalendarPreferences()
p.update('vendredi après-midi, pas avant 15 heures')
assert p.periode == 'APRES_MIDI' and p.apres == '15:00' and p.avant is None, p
print('OK 1 — pas avant 15 h = borne inférieure seulement')
p2 = CalendarPreferences()
p2.update('vendredi après-midi avant 17 heures')
assert p2.avant == '17:00' and p2.apres is None, p2
print('OK 2 — avant 17 h = borne supérieure seulement')
p3 = CalendarPreferences()
p3.update('entre 15 heures et 17 heures')
assert p3.avant is None
print('OK 3 — aucune borne haute inventée')
slots = [
    {'slot_id': 1, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '14:00'},
    {'slot_id': 2, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '15:00'},
    {'slot_id': 3, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '16:00'},
    {'slot_id': 4, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '17:00'},
]
with patch('src.agent.calendar_tools.rechercher_creneaux_par_date', return_value=slots):
    d = SmartBookingDialogue()
    d.memoire.date = '2099-01-02'
    r = d.repondre('IRM du genou gauche vendredi après-midi, pas avant 15 heures')
    assert r['status'] == 'EXAM_TO_CONFIRM' and d.memoire.time is None
    print('OK 4 — heure de préférence non mémorisée comme heure exacte')
    r = d.repondre('oui')
    assert r['status'] == 'SLOTS_PROPOSED', r
    assert [x['slot_time'] for x in d.creneaux_proposes] == ['15:00', '16:00', '17:00']
    print('OK 5 — propositions 15 h, 16 h, 17 h après confirmation')
print('BILAN 5/5 — tests horaires sans écriture SQLite')
