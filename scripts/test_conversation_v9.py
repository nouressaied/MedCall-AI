"""Replays V8 failures; genuine SQLite writes only on a temporary fixture.
Whisper, WP5 and RAG boundaries are mocked; actual dialogue and safety logic run.
"""
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, date
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from src.agent import existing_v4, wp7
from src.agent.confirmation import decision_confirmation
from src.agent.conversation_v3 import correction_target, farewell, fasting_question
from src.agent.booking_dialogue import _nom_reservation, _au_nom
from src.audio.temporal_confirmation import confirmer_temporel
from src.qualification.security_filter import filtrer_demande
from src.storage import database
from scripts import test_conversation_v4 as v4
from scripts import test_conversation_v7 as prior
from scripts.test_conversation_v3 import load_core, dialogue, no_entities

class Frozen(datetime):
    @classmethod
    def now(cls,tz=None):
        return cls(2026,12,4,10,tzinfo=tz)

class Rules(unittest.TestCase):
    def test_confirmation_contexts(self):
        for stage, text in [('CONFIRM_CANCEL', "Oui, je confirme l'annulation"), ('CONFIRM_MOVE', 'Oui je confirme le déplacement')]:
            self.assertTrue(existing_v4.business_reply(text, {existing_v4.KEY:{'step':stage}}))
            self.assertFalse(existing_v4.business_reply('Oui mais je ne suis pas sûre', {existing_v4.KEY:{'step':stage}}))
        self.assertEqual(decision_confirmation('Oui je confirme l’annulation','move'),'UNKNOWN')
        self.assertEqual(decision_confirmation('Oui je confirme le déplacement','cancellation'),'UNKNOWN')
    def test_hour_choices(self):
        s={'slot_id':4,'slot_date':'2026-12-10','slot_time':'16:00'}
        for t in ['Je confirme 16 heures','Je choisis 16h','16h','16:00','Oui je prends 16 heures','16 heures me convient']:
            self.assertEqual(existing_v4.choose(t,[s]),s,t)
        for t in ['Non 16h','16 ou 17 heures','16h et 17h','6 heures','16h60','Je ne confirme pas 16h','Peut-être 16h']:
            self.assertIsNone(existing_v4.choose(t,[s]),t)
    def test_date_hour_and_weekday(self):
        with patch.object(existing_v4,'datetime',Frozen):
            for t in ['Jeudi 10 décembre à 16h','Jeudi le 10 décembre à 16 heures','Jeudi 10 décembre l’après-midi','Finalement je préfère jeudi']:
                self.assertEqual(existing_v4.date_input(t),'2026-12-10',t)
            self.assertIsNone(existing_v4.date_input('Mardi 10 décembre à 16h'))
    def test_name_punctuation_and_elision(self):
        self.assertEqual(_nom_reservation("Je m'appelle Coquette. Test."),'Coquette Test')
        self.assertIsNone(_nom_reservation('Coquette 21'))
        self.assertEqual(_au_nom('Émilie Dupont'),'au nom d’Émilie Dupont')
    def test_unknown_errors_and_farewells(self):
        for t in ['Je me suis trompée dedans','Je me suis trempée de non','Je vais corriger mon','Je veux cogner mon nom']:
            self.assertEqual(correction_target(t),'unknown',t)
        self.assertTrue(farewell('D’accord, à bientôt.'))
        self.assertFalse(farewell('À bientôt mais je ne peux plus respirer'))
        self.assertFalse(farewell('Au revoir, je veux annuler mon rendez-vous'))
    def test_fasting_not_anatomy(self):
        for t in ['Dois-je venir sans rien manger ?', 'Puis-je prendre mon petit-déjeuner ?', 'Est-ce que je peux manger avant ?']:
            self.assertTrue(fasting_question(t),t)
        self.assertFalse(fasting_question('Je voudrais unir IRM du jeûne au 3 mars du prochain à 11 heures.'))

class SQLiteFlows(unittest.TestCase):
    setUp=v4.RealSQLite.setUp
    state=v4.RealSQLite.state
    def wp7_turn(self,text,s,frustration=False):
        return wp7.turn(text,s,existing_v4.handle,Mock(return_value={'frustration_detected':frustration,'frustration_score':.98 if frustration else .1}),filtrer_demande)
    def test_move_with_false_positive_keeps_reference(self):
        before=self.state(); s={}
        offered={'slot_id':2,'slot_date':self.next,'slot_time':'11:00'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'),patch.object(existing_v4,'exam_label',return_value='IRM fictive'),patch.object(existing_v4,'chercher_creneaux',return_value={'slots':[offered]}):
            for text in ['Je voudrais consulter mon rendez-vous',str(self.id),'Patient Fictif','Je voudrais le déplacer',self.next]:
                self.wp7_turn(text,s)
            self.assertEqual(s[existing_v4.KEY]['step'],'CHOOSE')
            a=self.wp7_turn('Je confirme 11 heures',s,True)
            self.assertIn('Confirmez',a); self.assertEqual(s[existing_v4.KEY]['step'],'CONFIRM_MOVE'); self.assertEqual(self.state(),before)
            a=self.wp7_turn('Oui, je confirme le déplacement',s,True)
            self.assertIn('déplacé',a); self.assertNotIn(existing_v4.KEY,s)
            a,slots,r=self.state(); self.assertEqual(a[0][:2],(self.id,2)); self.assertEqual(slots[:2],[(1,'AVAILABLE'),(2,'BOOKED')]); self.assertEqual(r[0][0],self.id)
    def test_cancel_with_false_positive_archives_once(self):
        before=self.state(); s={}
        with tempfile.TemporaryDirectory() as tmp, patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'),patch.object(existing_v4,'exam_label',return_value='IRM fictive'):
            for t in ['Je voudrais annuler mon rendez-vous',str(self.id),'Patient Fictif']:
                self.wp7_turn(t,s)
            self.assertEqual(self.state(),before)
            self.assertIn('annulé',self.wp7_turn('Oui, je confirme l’annulation',s,True))
            self.assertEqual(self.state()[0],[]); self.assertEqual(self.state()[1][0],(1,'AVAILABLE'))
            with closing(database.get_connection()) as c:
                self.assertEqual(c.execute('SELECT original_appointment_id FROM appointment_cancellations').fetchall()[0][0],self.id)
                self.assertEqual(c.execute('SELECT count(*) FROM appointment_cancellations').fetchone()[0],1)
    def test_unoffered_hour_never_changes_record(self):
        before=self.state(); s={existing_v4.KEY:{'step':'CHOOSE','original':self.original,'slots':[{'slot_id':2,'slot_date':self.next,'slot_time':'11:00'}]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'):
            a=self.wp7_turn('Je confirme 6 heures',s,True)
            self.assertIn('jour est bien enregistré',a); self.assertEqual(s[existing_v4.KEY]['step'],'CHOOSE'); self.assertEqual(self.state(),before)
    def test_emergency_overrides_cancel(self):
        before=self.state();s={existing_v4.KEY:{'step':'CONFIRM_CANCEL','original':self.original}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'):
            a=self.wp7_turn('Oui je confirme l’annulation, je ne peux plus respirer',s,True)
            self.assertIn('urgence',a);self.assertEqual(self.state(),before);self.assertNotIn(existing_v4.KEY,s)
    def test_explicit_cancel_after_transfer_offer(self):
        s={existing_v4.KEY:{'step':'CONFIRM_CANCEL','original':self.original}};wp7.state(s)['phase']='OFFERED'
        with tempfile.TemporaryDirectory() as tmp,patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'):
            a=self.wp7_turn('Oui je confirme l’annulation',s,True)
            self.assertIn('annulé',a);self.assertEqual(self.state()[0],[])
    def test_plain_yes_to_offer_does_not_cancel(self):
        before=self.state();s={existing_v4.KEY:{'step':'CONFIRM_CANCEL','original':self.original}};wp7.state(s)['phase']='OFFERED'
        with tempfile.TemporaryDirectory() as tmp,patch.object(wp7,'AUDIT',Path(tmp)/'audit.jsonl'):
            self.wp7_turn('Oui',s,True);self.assertEqual(self.state(),before);self.assertEqual(wp7.state(s)['phase'],'TRANSFERRED')

class Recap(unittest.TestCase):
    setUp=prior.Tests.setUp
    tearDown=prior.Tests.tearDown
    turn=prior.Tests.turn
    def test_error_without_negative_does_not_offer_transfer(self):
        a=self.turn('Je me suis trompée dedans');self.assertIn('Quelle information',a);self.assertEqual(self.d.memoire.slot_id,123);self.pred.assert_not_called()
        a=self.turn('Je veux cogner mon nom');self.assertIn('corriger votre nom',a);self.assertEqual(self.d.memoire.patient_name,'Patient Fictif')
        a=self.turn('Oui exactement');self.assertIn('clavier',a);self.assertIsNone(self.d.memoire.patient_name);self.assertEqual(self.d.memoire.slot_id,123)
    def test_repeated_clarifications_are_distinct(self):
        a=self.turn('Non, tu t’es trompée de non');b=self.turn('Je vais corriger mon');c=self.turn('Non')
        self.assertEqual(len({a,b,c}),3);self.assertEqual(self.d.memoire.slot_id,123);self.assertEqual(self.d.memoire.patient_name,'Patient Fictif')
    def test_change_date_preserves_name_and_period(self):
        self.s['_wp2_stt_words']=[{'word':'jeudi','probability':.95}]
        d='2026-12-10';slots=[{'slot_id':456,'exam_id':'EX001','slot_date':d,'slot_time':'14:00'},{'slot_id':457,'exam_id':'EX001','slot_date':d,'slot_time':'16:00'}]
        with patch.object(existing_v4,'datetime',Frozen),patch.object(self.d,'_today_tunis',return_value=date(2026,12,4)),patch('src.agent.smart_booking_dialogue.chercher_creneaux',side_effect=lambda *a,**kw:{'status':'SLOTS_FOUND','slots':[dict(slot) for slot in slots]}) as reader:
            a=self.turn('Finalement, je préfère jeudi');self.assertIn('14 heures',a);self.assertEqual(self.d.memoire.date,d);self.assertIsNone(self.d.memoire.slot_id)
            a=self.turn('Oui, l’après-midi');self.assertIn('16 heures',a);self.assertEqual(reader.call_args.kwargs['periode'],'APRES_MIDI');self.assertEqual(reader.call_args.kwargs['date'],d)
            # The source-only ZIP deliberately does not include the exam catalogue.
            with patch('src.agent.conversation_memory.extraire_entites',side_effect=no_entities):
                a=self.turn('Le premier')
            self.assertIn('confirmez',a);self.assertEqual(self.d.memoire.patient_name,'Patient Fictif');self.assertEqual(self.d.memoire.slot_id,456)
    def test_low_confidence_date_and_combined_yes(self):
        self.s['_wp2_stt_words']=[{'word':'jeudi','probability':.4}]
        d='2026-12-10';slot={'slot_id':456,'exam_id':'EX001','slot_date':d,'slot_time':'14:00'}
        with patch.object(existing_v4,'datetime',Frozen),patch.object(self.d,'_today_tunis',return_value=date(2026,12,4)),patch('src.agent.smart_booking_dialogue.chercher_creneaux',return_value={'status':'SLOTS_FOUND','slots':[slot]}) as reader:
            a=self.turn('Finalement, je préfère jeudi');self.assertIn('bien dit jeudi',a);reader.assert_not_called();self.assertEqual(self.d.memoire.slot_id,123)
            a=self.turn('Oui, l’après-midi');self.assertIn('14 heures',a);self.assertEqual(reader.call_args.kwargs['periode'],'APRES_MIDI');self.assertEqual(reader.call_args.kwargs['date'],d);self.assertNotIn('_wp2_temporal_pending',self.s)
    def test_farewell_does_not_call_model_or_database(self):
        a=self.turn('D’accord, à bientôt');self.assertIn('Au revoir',a);self.assertEqual(wp7.state(self.s)['phase'],'CLOSED');self.pred.assert_not_called();self.assertIsNone(self.d.memoire.slot_id)

class Rag(unittest.TestCase):
    def test_context_food_synonym(self):
        ns=load_core();s={'booking':dialogue('IDLE'),'cancellation':None,'dernier_examen':{'description':'IRM genou','modality':'IRM','anatomy':'genou'}}
        a=ns['traiter_message']('Dois-je venir sans rien manger ?',s)
        self.assertEqual(a,'Réponse documentaire simulée');args=ns['traiter_demande_rag'].call_args.kwargs;self.assertIn('IRM genou',args['question']);self.assertEqual(args['intention'],'EXAM_INFO');ns['classifier_intention'].assert_not_called()
    def test_homophone_no_rag_or_booking_write(self):
        ns=load_core();s={'booking':dialogue('IDLE'),'cancellation':None}
        a=ns['traiter_message']('Je voudrais unir IRM du jeûne au 3 mars du prochain à 11 heures.',s)
        self.assertIn('région',a);ns['traiter_demande_rag'].assert_not_called();s['booking'].booking_function.assert_not_called()
    def test_food_no_documents_specific_abstention(self):
        # Import may require vector-search packages absent on an isolated machine;
        # no embedding or RAG model is invoked when the reader is mocked.
        from src.rag import exam_generator
        with patch.object(exam_generator,'rechercher_passages_examen',return_value=[]):
            ans=exam_generator.generer_reponse_examen('Pour une IRM du genou, dois-je venir sans rien manger ?')
        self.assertIn('jeûne',ans['answer']);self.assertEqual(ans['sources'],[])

if __name__=='__main__': unittest.main(verbosity=2)
