"""Tests isolés WP6 : exclusions de jours sans accès à SQLite."""
from unittest.mock import patch
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from src.agent.conversation_state import CalendarPreferences
import sys, types
storage = types.ModuleType('src.storage')
storage.__path__=[]
availability = types.ModuleType('src.storage.availability')
availability.rechercher_creneaux_par_date = lambda *args, **kwargs: []
sys.modules.setdefault('src.storage', storage)
sys.modules.setdefault('src.storage.availability', availability)
booking_dialogue = types.ModuleType('src.agent.booking_dialogue')
booking_dialogue._date_preferee = lambda text: '2026-11-20'
sys.modules.setdefault('src.agent.booking_dialogue', booking_dialogue)
from src.agent.calendar_tools import chercher_creneaux

pref = CalendarPreferences()
pref.update('Ce qui reste de la semaine, tous les jours sauf samedi')
assert pref.week_scope == 'REMAINING_WEEK' and pref.excluded_weekdays == {5}
print('OK préférence exclure samedi')
pref.update('Je ne suis pas disponible le samedi, je t avais dit sauf samedi')
assert pref.excluded_weekdays == {5}
print('OK correction répétée conserve exclusion')
pref2 = CalendarPreferences()
pref2.update('vendredi après-midi pas avant 15 heures')
assert pref2.periode == 'APRES_MIDI' and pref2.apres == '15:00' and pref2.avant is None
print('OK borne horaire non exacte')
jour = datetime.now(ZoneInfo('Africa/Tunis')).date()
start = jour + timedelta(days=7-jour.weekday())
def fake_slots(exam_id,date,limite):
    return [{'slot_id': i+1, 'exam_id':exam_id,'slot_date':date,'slot_time':'16:00','status':'AVAILABLE'} for i in range(1)]
with patch('src.agent.calendar_tools.rechercher_creneaux_par_date', side_effect=fake_slots):
    r=chercher_creneaux('EX001',week_scope='NEXT_WEEK', excluded_weekdays={5},limite=10)
    assert r['status']=='SLOTS_FOUND'
    assert len(r['slots'])==6 and all(datetime.fromisoformat(s['slot_date']).weekday()!=5 for s in r['slots'])
print('OK exclusion appliquée AVANT sélection')
assert chercher_creneaux('EX001', excluded_weekdays={7})['status']=='INVALID_EXCLUSIONS'
print('OK validation filtres')
print('BILAN 5/5')
