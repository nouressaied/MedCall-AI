"""Tests indépendants du projet: modules SQL et dialogue simulés."""
import sys, types
from datetime import date, timedelta
from dataclasses import dataclass
from unittest.mock import patch

# Permet d'exécuter les tests sans accéder à la base du patient.
if 'src.storage.availability' not in sys.modules:
    if 'src.storage' not in sys.modules:
        storage = types.ModuleType('src.storage'); storage.__path__ = []
        sys.modules['src.storage'] = storage
    av = types.ModuleType('src.storage.availability')
    av.rechercher_creneaux_par_date = lambda *a, **kw: []
    av.rechercher_creneaux = lambda *a, **kw: []
    sys.modules['src.storage.availability'] = av


if 'src.storage.center_closures' not in sys.modules:
    closures = types.ModuleType('src.storage.center_closures')
    closures.consulter_ouverture_centre = lambda *a, **kw: {
        'status': 'OPEN',
        'is_open': True
    }
    sys.modules['src.storage.center_closures'] = closures

if 'src.agent.booking_dialogue' not in sys.modules:
    bd = types.ModuleType('src.agent.booking_dialogue')
    @dataclass
    class FakeMemoire:
        exam_id: str | None = None
        date: str | None = None
    @dataclass
    class FakeDialogue:
        memoire: FakeMemoire = None
        creneaux_proposes: list = None
        def __post_init__(self):
            self.memoire = self.memoire or FakeMemoire()
            self.creneaux_proposes = self.creneaux_proposes or []
        def _rep(self, status, answer, **kwargs):
            return {'status':status,'answer':answer,**kwargs}
        def repondre(self, texte):
            return self._rep('FAKE', texte)
        def _rechercher(self):
            return self._rep('FAKE', 'Legacy')
    bd.BookingDialogue = FakeDialogue
    bd._date_orale = lambda d: d
    bd._heure_orale = lambda h: h
    bd._date_preferee = lambda t: (date.today() + timedelta(days=1)).isoformat()
    sys.modules['src.agent.booking_dialogue'] = bd

from src.agent.calendar_tools import chercher_creneaux
from src.agent.conversation_state import CalendarPreferences
from src.agent.smart_booking_dialogue import SmartBookingDialogue

TEST_SLOTS = [
    {'slot_id': 1, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '09:00'},
    {'slot_id': 2, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '13:00'},
    {'slot_id': 3, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '15:00'},
    {'slot_id': 4, 'exam_id': 'EX001', 'slot_date': '2099-01-02', 'slot_time': '17:00'},
]


def run():
    count = 0
    with patch('src.agent.calendar_tools.rechercher_creneaux_par_date', return_value=TEST_SLOTS):
        a = chercher_creneaux('EX001', date='2099-01-02', periode='APRES_MIDI')
        assert [s['slot_id'] for s in a['slots']] == [2, 3, 4]
        count += 1; print('OK après-midi')
        a = chercher_creneaux('EX001', date='2099-01-02', apres='15:00')
        assert [s['slot_id'] for s in a['slots']] == [3, 4]
        count += 1; print('OK pas avant 15 h')
        a = chercher_creneaux('EX001', date='2099-01-02', avant='13:00')
        assert [s['slot_id'] for s in a['slots']] == [1, 2]
        count += 1; print('OK avant 13 h')
        p = CalendarPreferences(); p.update('Je veux un rendez-vous vendredi après-midi, pas avant 15 heures')
        assert p.periode == 'APRES_MIDI' and p.apres == '15:00' and p.date
        count += 1; print('OK extraction préférences')
        p = CalendarPreferences(); p.update('le deuxième me convient')
        assert not p.active and p.date is None
        count += 1; print('OK aucun faux filtre')
        d = SmartBookingDialogue()
        d.preferences.periode = 'APRES_MIDI'
        d.memoire.exam_id = 'EX001'; d.memoire.date = '2099-01-02'
        res = d._rechercher()
        assert res['status'] == 'SLOTS_PROPOSED' and [s['slot_id'] for s in d.creneaux_proposes] == [2, 3, 4]
        count += 1; print('OK BookingDialogue intégré en lecture')
    print(f'BILAN {count}/{count} tests calendrier WP6 OK (sans écriture SQLite)')


if __name__ == '__main__':
    run()
