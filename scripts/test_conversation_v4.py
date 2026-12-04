"""V4: synthetic conversation + real SQLite temporary DB, no models or patient data."""
import os
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
from zoneinfo import ZoneInfo
from scripts.test_conversation_v3 import dialogue, load_core
from src.agent import existing_v4, wp7
from src.audio.temporal_confirmation import confirmer_temporel
from src.storage import database, reschedule_v4
from src.storage.booking import reserver_creneau

class AdaptiveCalendar(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{'MEDCALL_CONVERSATION_V4':'1'});p.start();self.addCleanup(p.stop)
        self.d=dialogue()
        p=patch.object(self.d,'_today_tunis',return_value=date(2026,12,3));p.start();self.addCleanup(p.stop)
        def slots(exam_id, date, limite=5000):
            d=datetime.fromisoformat(date).date()
            times=[] if d.weekday()==6 else ['09:00','11:00'] if d.weekday()==5 else ['09:00','11:00','14:00','16:00']
            return [dict(slot_id=d.toordinal()*10+i+1,exam_id=exam_id,slot_date=date,slot_time=h) for i,h in enumerate(times)][:limite]
        self.reader=patch('src.agent.calendar_tools.rechercher_creneaux_par_date',side_effect=slots);self.reader.start();self.addCleanup(self.reader.stop)
        # calendar_tools computes its own current time. Freeze it independently.
        import src.agent.calendar_tools as ct
        class Frozen(datetime):
            @classmethod
            def now(cls,tz=None): return cls(2026,12,3,12,tzinfo=tz)
        p=patch.object(ct,'datetime',Frozen);p.start();self.addCleanup(p.stop)
    def tearDown(self): self.d.booking_function.assert_not_called()
    def week(self): return self.d.repondre('Oui, la semaine prochaine sauf lundi et vendredi.')
    def test_all_available_days_before_hours(self):
        r=self.week();self.assertEqual(r['status'],'DAYS_PROPOSED');self.assertEqual(r['dates'],['2026-12-08','2026-12-09','2026-12-10','2026-12-12']);self.assertEqual(self.d.creneaux_proposes,[])
    def test_day_period_keeps_week(self):
        self.week();r=self.d.repondre('Mercredi après-midi.');self.assertEqual(r['status'],'SLOTS_PROPOSED');self.assertEqual([(s['slot_date'],s['slot_time']) for s in r['slots']],[('2026-12-09','14:00'),('2026-12-09','16:00')]);self.assertEqual(self.d.preferences.excluded_weekdays,{0,4})
    def test_period_filters_week_days(self):
        self.week();r=self.d.repondre("Je préfère l'après-midi.");self.assertEqual(r['dates'],['2026-12-08','2026-12-09','2026-12-10'])
    def test_excluded_day_does_not_book(self):
        self.week();r=self.d.repondre('Vendredi');self.assertEqual(r['status'],'DATE_PREFERENCE_REQUIRED');self.assertIsNone(self.d.memoire.slot_id)
    def test_exact_day_hour_selects_without_writing(self):
        self.week();r=self.d.repondre('Mardi à 11 heures');self.assertEqual(r['status'],'PATIENT_NAME_REQUIRED');self.assertEqual(self.d.memoire.time,'11:00');self.assertEqual(self.d.memoire.booking_state,'SLOT_SELECTED')
    def test_audio_offered_day_reaches_calendar(self):
        self.week();r=confirmer_temporel('Mercredi après-midi',{'booking':self.d},lambda t,s:self.d.repondre(t),from_audio=True);self.assertEqual(r['slots'][0]['slot_date'],'2026-12-09')
    def test_rejection_excludes_slots(self):
        self.week();r=self.d.repondre('Mardi');self.assertEqual(len(r['slots']),4);r=self.d.repondre('Aucun de ces créneaux ne me convient');self.assertNotIn('2026-12-08',r['dates']);self.assertEqual(r['dates'],['2026-12-09','2026-12-10','2026-12-12'])

class RealSQLite(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        p=patch.object(database,'DB_PATH',Path(self.temp.name)/'test.db');p.start();self.addCleanup(p.stop)
        database.initialiser_database()
        # Add exactly the existing cancellation table schema; no real DB opened.
        from scripts.test_wp6_sqlite_isole import SCHEMA
        schema=SCHEMA[SCHEMA.index('CREATE TABLE appointment_cancellations'):SCHEMA.index('INSERT INTO slots')]
        today=datetime.now(ZoneInfo('Africa/Tunis')).date();self.day=(today+timedelta(days=7-today.weekday())).isoformat();self.next=(date.fromisoformat(self.day)+timedelta(days=1)).isoformat()
        with closing(database.get_connection()) as c:
            c.executescript(schema)
            c.execute("INSERT INTO equipment(equipment_id,name,modality) VALUES(1,'TEST','IRM')")
            c.execute("INSERT INTO rooms(room_id,name,room_type) VALUES(1,'TEST','IRM')")
            c.execute("INSERT INTO exam_requirements(exam_id,duration_minutes,modality,required_equipment_modality,required_room_type,requires_doctor) VALUES('EX001',30,'IRM','IRM','IRM',0),('EX002',30,'IRM','IRM','IRM',0)")
            c.executemany("INSERT INTO slots(slot_id,exam_id,slot_date,slot_time,status) VALUES(?,?,?,?,?)",[(1,'EX001',self.day,'09:00','AVAILABLE'),(2,'EX001',self.next,'11:00','AVAILABLE'),(3,'EX001',self.next,'14:00','AVAILABLE'),(4,'EX002',self.next,'11:00','AVAILABLE'),(5,'EX002',self.next,'14:00','AVAILABLE')]);c.commit()
        result=reserver_creneau(1,'Patient Fictif');self.assertTrue(result['success']);self.id=result['appointment_id'];self.original=reschedule_v4.rechercher('Patient Fictif',reference=self.id)[0]
    def state(self):
        with closing(database.get_connection()) as c:
            return [tuple(r) for r in c.execute('SELECT * FROM appointments ORDER BY appointment_id')],[tuple(r) for r in c.execute('SELECT slot_id,status FROM slots ORDER BY slot_id')],[tuple(r) for r in c.execute('SELECT * FROM appointment_resources ORDER BY appointment_id')]
    def test_lookup_reference_name_and_date(self):
        self.assertEqual(reschedule_v4.rechercher('PATIENT FICTIF',date=self.day)[0]['appointment_id'],self.id);self.assertEqual(reschedule_v4.rechercher('Autre Patient',reference=self.id),[]);self.assertEqual(reschedule_v4.rechercher('',reference=self.id),[])
    def test_no_confirmation_no_write(self):
        before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,2));self.assertEqual(self.state(),before)
    def test_success_same_reference(self):
        self.assertTrue(reschedule_v4.deplacer(self.original,2,True));a,s,r=self.state();self.assertEqual(a[0][:2],(self.id,2));self.assertEqual(s[:2],[(1,'AVAILABLE'),(2,'BOOKED')]);self.assertEqual(r[0][0],self.id)
    def test_stale_snapshot(self):
        self.assertTrue(reschedule_v4.deplacer(self.original,2,True));before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,3,True));self.assertEqual(self.state(),before)
    def test_wrong_exam(self):
        before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,4,True));self.assertEqual(self.state(),before)
    def test_resource_conflict(self):
        self.assertTrue(reserver_creneau(4,'Autre Patient')['success']);before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,2,True));self.assertEqual(self.state(),before)
    def test_closed_target(self):
        with closing(database.get_connection()) as c: c.execute('INSERT INTO center_closures VALUES(?,?)',(self.next,'TEST'));c.commit()
        before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,2,True));self.assertEqual(self.state(),before)
    def test_rollback_after_old_slot_update(self):
        with closing(database.get_connection()) as c: c.execute("CREATE TRIGGER reject_resources BEFORE INSERT ON appointment_resources BEGIN SELECT RAISE(ABORT,'test'); END");c.commit()
        before=self.state();self.assertFalse(reschedule_v4.deplacer(self.original,2,True));self.assertEqual(self.state(),before)
    def test_no_llm_existing_move_flow(self):
        s={};before=self.state()
        with patch.object(existing_v4,'exam_label',return_value='IRM fictive'), patch.object(existing_v4,'chercher_creneaux',return_value={'slots':[{'slot_id':2,'slot_date':self.next,'slot_time':'11:00'}]}):
            for t in ['Je souhaite déplacer mon rendez-vous',f'Le numéro {self.id}','Patient Fictif',self.next,'Le premier']:
                ans=existing_v4.handle(t,s)
            self.assertIn('Confirmez',ans);self.assertEqual(self.state(),before)
            self.assertIn('déplacé',existing_v4.handle('Oui, je confirme',s));self.assertNotIn(existing_v4.KEY,s)
    def test_cancel_requires_confirmation_and_archives(self):
        s={};before=self.state()
        with patch.object(existing_v4,'exam_label',return_value='IRM fictive'):
            for t in ['Je souhaite annuler mon rendez-vous',str(self.id),'Patient Fictif']: ans=existing_v4.handle(t,s)
        self.assertIn('Confirmez',ans);self.assertEqual(self.state(),before);self.assertIn('annulé',existing_v4.handle('Oui je confirme',s));self.assertEqual(self.state()[0],[])
        with closing(database.get_connection()) as c:self.assertEqual(c.execute('SELECT verification_method FROM appointment_cancellations').fetchone()[0],'NAME_DATE_TIME_UNVERIFIED')
    def test_lookup_without_reference(self):
        s={}
        with patch.object(existing_v4,'exam_label',return_value='IRM fictive'):
            for t in ['Je souhaite consulter mon rendez-vous','Sans numéro','Patient Fictif',self.day]: ans=existing_v4.handle(t,s)
        self.assertIn('IRM fictive',ans)
    def test_wrong_identity_no_disclosure(self):
        s={};before=self.state()
        for t in ['Je souhaite consulter mon rendez-vous',str(self.id),'Autre Patient']: ans=existing_v4.handle(t,s)
        self.assertIn('pas de correspondance',ans);self.assertEqual(self.state(),before)
    def test_negative_confirmation_no_write(self):
        s={};before=self.state()
        with patch.object(existing_v4,'exam_label',return_value='IRM fictive'):
            for t in ['Je souhaite annuler mon rendez-vous',str(self.id),'Patient Fictif']:existing_v4.handle(t,s)
        self.assertIn('inchangé',existing_v4.handle('Non',s));self.assertEqual(self.state(),before)

class Integration(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{'MEDCALL_CONVERSATION_V4':'1'});p.start();self.addCleanup(p.stop)
        self.ns=load_core();self.s={'booking':dialogue('IDLE'),'cancellation':None,'booking_clarification_pending':False};self.core=self.ns['traiter_message']
    def test_route_continues_without_classifier(self):
        self.assertIn('numéro',self.core('J’ai un rendez-vous et je souhaite le déplacer.',self.s));self.assertIn('nom',self.core('Mon numéro de réservation est 20',self.s));self.ns['classifier_intention'].assert_not_called()
    def test_invalid_weekday_date(self):
        self.assertIsNone(existing_v4.date_input('Mardi 9 décembre 2026'));self.assertIsNone(existing_v4.date_input('Pas jeudi'));self.assertIsNone(existing_v4.date_input('mardi ou mercredi'))
    def test_emergency_clears_existing_session(self):
        self.s[existing_v4.KEY]={'step':'CONFIRM_MOVE'}
        with tempfile.TemporaryDirectory() as tmp,patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'):
            core=Mock();ans=wp7.turn('J ai du mal à respirer',self.s,core,Mock(),Mock(return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}));self.assertIn('urgence',ans);core.assert_not_called();self.assertNotIn(existing_v4.KEY,self.s)

if __name__=='__main__':unittest.main(verbosity=2)
