"""V3 regression tests: exact source logic, simulated RAG/calendar/models; no real DB.
Run: python -m scripts.test_conversation_v3
"""
import ast
from datetime import date, datetime, timedelta
from pathlib import Path
import os
import re
import tempfile
import unicodedata
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from src.agent.conversation_v3 import (
    split_exam_confirmation, week_preference, apply_week_preference,
    weekday_reference, exam_reference, explicit_demo_cancel,
)
from src.agent.conversation_state import CalendarPreferences
from src.agent.confirmation import decision_confirmation
from src.agent.context_guard import classify_information_interruption
from src.agent.smart_booking_dialogue import SmartBookingDialogue
from src.agent import wp7
from src.audio.temporal_confirmation import confirmer_temporel
from src.qualification.appointment_router import qualifier_demande
from src.qualification.administrative_info import repondre_administratif

ACTIVE = {'EXAM_TO_CONFIRM', 'EXAM_CONFIRMED', 'SLOT_SELECTED', 'AWAITING_CONFIRMATION'}
TODAY = date(2026, 12, 3)
TZ = ZoneInfo('Africa/Tunis')


def no_entities(*args, **kwargs):
    return {k: None for k in ('modality', 'anatomy', 'laterality', 'date', 'time')}


def fake_entities(text):
    data = no_entities()
    if 'irm' in text.casefold() and 'genou' in text.casefold():
        data.update(modality='IRM', anatomy='genou')
    return data


def dialogue(state='EXAM_TO_CONFIRM'):
    d = SmartBookingDialogue(allow_booking=True,
                             booking_function=Mock(side_effect=AssertionError('Unexpected write')))
    if state != 'IDLE':
        d.memoire.exam_id = 'EX001'
        d.memoire.exam_name = 'IRM du genou droit'
        d.memoire.modality = 'IRM'
        d.memoire.anatomy = 'genou'
        d.memoire.laterality = 'droite'
        d.memoire.booking_state = state
    return d


def fake_slots(exam_id, date, limite=5000):
    day = datetime.fromisoformat(date).date()
    if day.weekday() == 6:
        return []
    return [{'slot_id': day.toordinal()*10+i, 'exam_id': exam_id,
             'slot_date': date, 'slot_time': h}
            for i, h in enumerate(('09:00', '11:00', '14:00'), 1)][:limite]


class Rules(unittest.TestCase):
    def test_combined_affirmation_and_exclusions(self):
        p = split_exam_confirmation('Oui, la semaine prochaine sauf lundi et vendredi.')
        self.assertIsNotNone(p)
        prefs = CalendarPreferences()
        apply_week_preference(prefs, p)
        self.assertEqual(prefs.week_scope, 'NEXT_WEEK')
        self.assertEqual(prefs.excluded_weekdays, {0, 4})
        self.assertIsNone(prefs.date)

    def test_comma_less_stt_list(self):
        prefs = CalendarPreferences()
        apply_week_preference(prefs, split_exam_confirmation('Oui, la semaine prochaine sauf lundi, mardi et vendredi.'))
        self.assertEqual(prefs.excluded_weekdays, {0, 1, 4})

    def test_exclusion_is_not_requested_date(self):
        prefs = CalendarPreferences()
        apply_week_preference(prefs, 'sauf lundi')
        self.assertEqual(prefs.excluded_weekdays, {0})
        self.assertIsNone(prefs.date)

    def test_no_confirmation_when_uncertain_or_mixed(self):
        for t in ('Non, la semaine prochaine sauf lundi', 'Oui mais je ne sais pas',
                  'Oui, la semaine prochaine sauf lundi et vous êtes nul',
                  'Oui, mercredi ou vendredi', 'Oui, j’ai du mal à respirer'):
            with self.subTest(t=t): self.assertIsNone(split_exam_confirmation(t))

    def test_existing_route_overrides_wrong_neural_intent(self):
        for t in ('Bonjour, j’ai un rendez-vous et je souhaite le déplacer',
                  'J’ai un rendez-vous et je souhaite le recaler',
                  'J’ai un rendez-vous et je souhaite le modifier'):
            with self.subTest(t=t):
                self.assertEqual(qualifier_demande(t, 'BOOK_APPOINTMENT')['route'], 'EXISTING_APPOINTMENT')
        self.assertEqual(qualifier_demande('Je voudrais prendre un rendez-vous', 'BOOK_APPOINTMENT')['route'], 'NEW_APPOINTMENT')

    def test_cancel_requires_explicit_request(self):
        self.assertTrue(explicit_demo_cancel('Je veux annuler mon rendez-vous'))
        for text in ('Mon rendez-vous a été annulé', 'Je ne veux pas annuler mon rendez-vous', 'Je veux modifier ou annuler mon rendez-vous'):
            self.assertFalse(explicit_demo_cancel(text))

    def test_date_reference(self):
        for t in ('Mardi prochain', 'Si c’est possible, mardi prochain', 'Mardi 8 décembre', 'Je voudrais mardi le 8 décembre'):
            self.assertEqual(weekday_reference(t, TODAY), (True, date(2026, 12, 8)))
        self.assertEqual(weekday_reference('Mardi 9 décembre', TODAY), (True, None))
        self.assertEqual(weekday_reference('Mardi 31 février', TODAY), (True, None))
        self.assertEqual(weekday_reference('mardi ou vendredi', TODAY), (False, None))

    def test_context_reference(self):
        self.assertTrue(exam_reference('Et combien dure cet examen ?'))
        self.assertTrue(exam_reference('J’ai dit, est-ce que je dois être à jeûne ?'))
        self.assertFalse(exam_reference('Combien dure un scanner du thorax ?'))
        self.assertFalse(exam_reference('Est-ce que cet examen permet de diagnostiquer mon cancer ?'))
        self.assertFalse(exam_reference('Je voudrais réserver cet examen'))

    def test_polite_final_confirmation_not_fuzzy(self):
        self.assertEqual(decision_confirmation('Oui, s’il vous plaît', 'booking'), 'YES')
        for t in ('Oui mais pas maintenant', 'Oui peut-être', 'Merci', 'Oui, la semaine prochaine'):
            self.assertNotEqual(decision_confirmation(t, 'booking'), 'YES')

    def test_natural_admin_date(self):
        with patch('src.qualification.administrative_info.extraire_date_administrative', return_value='2026-12-05'), \
             patch('src.qualification.administrative_info.consulter_ouverture_centre', return_value={'status':'CENTER_OPEN','opening_time':'08:00','closing_time':'13:00'}):
            result = repondre_administratif('Vous êtes ouvert samedi ?')
        self.assertIn('samedi 5 décembre 2026', result['answer'])
        self.assertIn('8 h à 13 h', result['answer'])


class Calendar(unittest.TestCase):
    def setUp(self):
        self.d = dialogue()
        self.session = {'booking': self.d, 'cancellation': None}
        self.reader = patch('src.agent.calendar_tools.rechercher_creneaux_par_date', side_effect=fake_slots)
        self.reader.start(); self.addCleanup(self.reader.stop)
        self.core = Mock(side_effect=lambda text, session: self.d.repondre(text))
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        p = patch.object(wp7, 'AUDIT', Path(self.temp.name)/'audit.jsonl')
        p.start(); self.addCleanup(p.stop)

    def tearDown(self):
        self.d.booking_function.assert_not_called()

    def test_voice_combined_confirmation_and_week_filters(self):
        result = confirmer_temporel('Oui, la semaine prochaine sauf lundi et vendredi.', self.session, self.core, from_audio=True)
        self.assertEqual(result['status'], 'SLOTS_PROPOSED')
        self.assertEqual(self.d.memoire.booking_state, 'EXAM_CONFIRMED')
        self.assertEqual(self.d.preferences.excluded_weekdays, {0, 4})
        self.assertTrue(all(datetime.fromisoformat(x['slot_date']).weekday() not in {0, 4, 6} for x in result['slots']))
        self.assertIsNone(self.d.memoire.slot_id)
        self.assertNotIn('_wp2_temporal_pending', self.session)

    def test_period_and_refusal_preserve_filters(self):
        self.d.repondre('Oui, la semaine prochaine sauf lundi et vendredi.')
        first = self.d.repondre('Je préfère l’après-midi.')
        self.assertEqual(first['status'], 'SLOTS_PROPOSED')
        self.assertTrue(all(x['slot_time'] >= '12:00' for x in first['slots']))
        ids = {x['slot_id'] for x in first['slots']}
        other = self.d.repondre('Aucun de ces créneaux ne me convient.')
        self.assertEqual(other['status'], 'SLOTS_PROPOSED')
        self.assertTrue(ids.isdisjoint(x['slot_id'] for x in other['slots']))
        self.assertEqual(self.d.preferences.excluded_weekdays, {0,4})
        self.assertTrue(all(datetime.fromisoformat(x['slot_date']).weekday() not in {0,4,6} and x['slot_time'] >= '12:00' for x in other['slots']))

    def test_wp7_neutral_combination_despite_false_positive(self):
        pred = Mock(return_value={'frustration_detected': True, 'frustration_score': .8})
        sec = Mock(return_value={'status': 'CONTINUE'})
        answer = wp7.turn('Oui, la semaine prochaine sauf lundi et vendredi', self.session,
                          lambda t,s: confirmer_temporel(t,s,lambda x,y:self.d.repondre(x)['answer'],from_audio=True),pred,sec)
        self.assertEqual(wp7.state(self.session)['phase'],'ACTIVE')
        self.assertEqual(self.d.memoire.booking_state,'EXAM_CONFIRMED')
        self.assertIn('créneau', answer)

    def test_emergency_before_combined_preference(self):
        self.core.reset_mock()
        sec=Mock(return_value={'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'})
        answer=wp7.turn('Oui, la semaine prochaine sauf lundi', self.session, self.core, Mock(),sec)
        self.core.assert_not_called()
        self.assertEqual(wp7.state(self.session)['phase'],'TRANSFERRED')
        self.assertIn('urgence',answer)

    def test_date_mismatch_never_reaches_calendar(self):
        self.d.memoire.confirm_exam()
        year = datetime.now(TZ).year + 1
        d = date(year, 1, 3)
        wrong_day = ('lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche')[(d.weekday()+1)%7]
        answer = confirmer_temporel(f'{wrong_day} 3 janvier {year}',self.session,self.core,from_audio=True)
        self.core.assert_not_called()
        self.assertIn('ne correspondent pas',answer)

    def test_confirmed_exam_explicit_date_bypasses_redundant_day_question(self):
        self.d.memoire.confirm_exam()
        with patch.object(self.d,'_today_tunis',return_value=TODAY), patch.object(self.d,'_rechercher',return_value={'status':'SLOTS_PROPOSED','answer':'Test'}) as reader:
            result=self.d.repondre('Mardi prochain')
        self.assertEqual(self.d.memoire.date,'2026-12-08')
        reader.assert_called_once()
        self.assertEqual(result['status'],'SLOTS_PROPOSED')
        self.assertIsNone(self.d.memoire.slot_id)

    def test_incomplete_name_v2_preserved(self):
        self.d.memoire.confirm_exam()
        self.d.memoire.select_slot(1,'2099-01-02','11:00')
        with patch('src.agent.booking_dialogue.extraire_entites',side_effect=no_entities), \
             patch('src.agent.conversation_memory.extraire_entites',side_effect=no_entities):
            result=self.d.repondre('Au nom de…')
        self.assertEqual(result['status'],'PATIENT_NAME_REQUIRED')
        self.assertIsNone(self.d.memoire.patient_name)


def load_core():
    """Execute exact app.py function bodies without importing microphone/models.
    The business dialogue is real; neural and I/O boundaries are simulated.
    """
    tree=ast.parse((Path(__file__).resolve().parents[1]/'app.py').read_text(encoding='utf8'))
    names={'normaliser_reponse','question_examen_contextuelle','_question_hors_reservation','_traiter_interruption_reservation'}
    core=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='traiter_message')
    funcs=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]+[core]
    rag=Mock(return_value={'module':'EXAM_RAG','status':'SUCCESS','answer':'Réponse documentaire simulée'})
    plan=SimpleNamespace(tool='EXAM_RAG',reason='TEST',decision={},llm_calls=0,steps=[])
    orch=SimpleNamespace(planifier=Mock(return_value=plan),executer=Mock(return_value={'handled':True,'tool':'EXAM_RAG','answer':'Première réponse documentaire simulée'}))
    def booking(d,t,session=None):
        return d.repondre(t)
    ns={'re':re,'unicodedata':unicodedata,'ETATS_ACTIFS':ACTIVE,'nouveau_dialogue':lambda:dialogue('IDLE'),
        'filtrer_demande':Mock(return_value={'status':'CONTINUE'}),
        'extraire_entites':fake_entities,'classify_information_interruption':classify_information_interruption,
        'refers_to_previous_doctor':lambda t:False,'_medecins_mentionnes':lambda t:False,
        '_demande_disponibilite_medecin':lambda t:False,
        'traduire_vers_anglais':Mock(return_value='exam question'),
        'classifier_intention':Mock(return_value={'intent':'BOOK_APPOINTMENT','score':.99}),
        'resoudre_intention':Mock(return_value={'intent':'BOOK_APPOINTMENT','decision':'XLM_ROBERTA','clarification_recommandee':False}),
        'qualifier_demande':qualifier_demande,'demande_dans_perimetre_medcall':lambda t:True,
        '_AGENT_WP6':orch,'traiter_demande_rag':rag,'_repondre_booking_avec_trace':Mock(side_effect=booking),
        '_debut_annulation':Mock(return_value='DEMO_CANCEL'), '_annulation_message':Mock(return_value='DEMO_PENDING')}
    exec(compile(ast.fix_missing_locations(ast.Module(body=funcs,type_ignores=[])),'<app-core-v3>','exec'),ns)
    return ns


class AppCore(unittest.TestCase):
    def setUp(self):
        self.ns=load_core()
        self.core=self.ns['traiter_message']
        self.d=dialogue('IDLE')
        self.session={'booking':self.d,'cancellation':None,'booking_clarification_pending':False}
        p=patch.dict(os.environ,{'MEDCALL_WP2_WP3_CANDIDATE':'0'});p.start();self.addCleanup(p.stop)

    def test_rag_context_survives_wrong_neural_prediction(self):
        self.core('Comment se déroule une IRM du genou ?',self.session)
        self.assertEqual(self.session['dernier_examen']['anatomy'],'genou')
        self.assertEqual(self.session['dernier_examen']['modality'],'IRM')
        self.ns['classifier_intention'].reset_mock()
        self.core('Et combien dure cet examen ?',self.session)
        self.ns['classifier_intention'].assert_not_called()
        args=self.ns['traiter_demande_rag'].call_args.kwargs
        self.assertIn('IRM genou',args['question'])
        self.assertEqual(args['intention'],'EXAM_INFO')
        self.assertEqual(args['entites']['anatomy'],'genou')
        self.assertEqual(self.session['booking'].memoire.booking_state,'IDLE')

    def test_anaphoric_question_without_context_does_not_book(self):
        self.assertIn('De quel examen',self.core('Et combien dure cet examen ?',self.session))
        self.ns['classifier_intention'].assert_not_called()
        self.ns['_repondre_booking_avec_trace'].assert_not_called()

    def test_politeness_no_new_booking(self):
        self.assertIn('Avec plaisir',self.core('D’accord, merci.',self.session))
        self.ns['classifier_intention'].assert_not_called()
        self.ns['_repondre_booking_avec_trace'].assert_not_called()

    def test_existing_modification_and_reference_are_safe(self):
        response=self.core('Bonjour, j’ai un rendez-vous et je souhaite le déplacer.',self.session)
        self.assertIn('vérifier votre identité',response)
        self.assertEqual(self.session['_wp7_route'],'EXISTING_APPOINTMENT')
        self.assertIn('identité',self.core('Mon numéro de réservation est 20',self.session))
        self.assertIn('identité',confirmer_temporel('Je voudrais le déplacer à jeudi',self.session,self.core,from_audio=True))
        self.assertEqual(self.session['booking'].memoire.booking_state,'IDLE')
        self.ns['_debut_annulation'].assert_not_called()
        self.ns['_repondre_booking_avec_trace'].assert_not_called()
        self.ns['classifier_intention'].assert_not_called()

    def test_existing_cancellation_demo_preserved_but_no_negated_cancel(self):
        self.core('Je ne veux pas annuler mon rendez-vous',self.session)
        self.ns['_debut_annulation'].assert_not_called()
        self.core('Je veux annuler mon rendez-vous',self.session)
        self.ns['_debut_annulation'].assert_called_once()

    def test_final_confirmation_not_reclassified_as_existing(self):
        self.d=dialogue('EXAM_TO_CONFIRM')
        self.d.memoire.confirm_exam()
        self.d.memoire.select_slot(1,'2099-01-02','11:00')
        self.d.memoire.set_patient_name('Patient Fictif')
        self.d.memoire.request_booking_confirmation()
        self.d.booking_function=Mock(return_value={'success':True,'exam_id':'EX001','appointment_id':99})
        self.session['booking']=self.d
        with patch('src.agent.conversation_memory.extraire_entites',side_effect=no_entities), \
             patch('src.agent.booking_dialogue.verifier_disponibilite',return_value={'available':True,'slot':{'slot_id':1}}):
            response=self.core('Oui, je confirme mon rendez-vous',self.session)
        self.assertIn('confirmé',response)
        self.d.booking_function.assert_called_once_with(1,'Patient Fictif')
        self.ns['_debut_annulation'].assert_not_called()

    def test_abandon_does_not_write(self):
        self.d=dialogue('EXAM_TO_CONFIRM');self.session['booking']=self.d
        response=self.core('Oubliez.',self.session)
        self.assertIn('Aucun nouveau rendez-vous',response)
        self.assertEqual(self.session['booking'].memoire.booking_state,'IDLE')
        self.d.booking_function.assert_not_called()

    def test_politeness_during_name_collection_not_a_name(self):
        self.d=dialogue();self.d.memoire.confirm_exam();self.d.memoire.select_slot(1,'2099-01-02','11:00')
        self.session['booking']=self.d
        self.assertIn('Avec plaisir', self.core('D’accord, merci.',self.session))
        self.assertIsNone(self.d.memoire.patient_name)
        self.assertEqual(self.d.memoire.booking_state,'SLOT_SELECTED')
        self.d.booking_function.assert_not_called()


if __name__=='__main__':unittest.main(verbosity=2)
