"""Regression tests: calendar and closures mocked; no appointment or SQLite writes."""
import unittest
from datetime import date
from unittest.mock import Mock, patch
from types import SimpleNamespace

from src.agent.availability_followup import (
    parse_availability_followup as parse, make_window, choose_offered_day,
)
from src.agent.smart_booking_dialogue import SmartBookingDialogue
from src.agent import smart_booking_dialogue as smart, booking_dialogue as base, wp7
from src.audio.temporal_confirmation import confirmer_temporel, KEY

TODAY = date(2026,12,2)
ANCHOR = date(2026,12,17)


def slot(i, day, hour='09:00'):
    return {'slot_id':i, 'exam_id':'EX001', 'slot_date':day, 'slot_time':hour, 'status':'AVAILABLE'}


class TemporalRules(unittest.TestCase):
    def test_after_explicit_date(self):
        r = parse('Oui, donne-moi les dates disponibles après le jeudi 17 décembre.')
        self.assertEqual(r.mode,'days')
        self.assertEqual(make_window(r,TODAY)[0], date(2026,12,18))

    def test_contextual_weekday(self):
        r = parse('Oui, je veux les dates ultérieures que jeudi.')
        self.assertEqual(make_window(r,TODAY,anchor=ANCHOR)[0],date(2026,12,18))
        with self.assertRaises(ValueError):
            make_window(r,TODAY)

    def test_inclusive_from(self):
        self.assertEqual(make_window(parse('À partir du 18 décembre'),TODAY)[0],date(2026,12,18))

    def test_before_exclusive(self):
        self.assertEqual(make_window(parse('Avant jeudi'),TODAY,anchor=ANCHOR)[1],date(2026,12,16))

    def test_mismatch_or_invalid_date(self):
        for text in ('Après le jeudi 18 décembre', 'Après le 31 février'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                make_window(parse(text),TODAY)

    def test_do_not_intercept_other_dialogue(self):
        for text in ('après-demain', 'oui je confirme', 'le premier', 'annuler',
                     'donne-moi les créneaux disponibles et annule mon rendez-vous',
                     'douleur thoracique intense après jeudi', 'après 15 heures', 'sauf lundi et samedi'):
            with self.subTest(text=text): self.assertIsNone(parse(text))

    def test_next_days(self):
        days = (date(2026,12,18),date(2026,12,19))
        self.assertEqual(make_window(parse('Les jours suivants'),TODAY,anchor=ANCHOR,offered_days=days)[0],date(2026,12,20))

    def test_repeat_preserves_bounds(self):
        start,end,_ = make_window(parse('Après le 17/12/2026'),TODAY)
        self.assertEqual((start,end),make_window(parse('Donne-moi les créneaux disponibles'),TODAY,anchor=ANCHOR,previous=(start,end))[:2])
        self.assertEqual((end-start).days,29)

    def test_choose_day_no_guess(self):
        days=(date(2026,12,18), date(2026,12,25))
        self.assertEqual(choose_offered_day('vendredi',days),(True,None))
        self.assertEqual(choose_offered_day('le deuxième',days),(True,days[1]))


class CalendarDialogue(unittest.TestCase):
    def setUp(self):
        self.write = Mock(side_effect=AssertionError('Unexpected booking write'))
        self.agent = SmartBookingDialogue(allow_booking=True,booking_function=self.write)
        self.agent.memoire.exam_id = 'EX001'
        self.agent.memoire.exam_name = 'Scanner thoracique'
        self.agent.memoire.booking_state = 'EXAM_CONFIRMED'
        self.agent.memoire.date = ANCHOR.isoformat()
        self.today = patch.object(SmartBookingDialogue,'_today_tunis',return_value=TODAY)
        self.today.start(); self.addCleanup(self.today.stop)
        self.closure = patch.object(smart,'consulter_ouverture_centre',return_value={'status':'CENTER_OPEN'})
        self.closure_mock = self.closure.start(); self.addCleanup(self.closure.stop)
        self.search = patch.object(smart,'rechercher_creneaux',return_value=[slot(1,'2026-12-17'),slot(2,'2026-12-18'),slot(3,'2026-12-18','11:00'),slot(4,'2026-12-19'),slot(5,'2026-12-21')])
        self.search_mock = self.search.start(); self.addCleanup(self.search.stop)
        self.filtered = patch.object(smart,'chercher_creneaux',return_value={'status':'NO_SLOTS','slots':[]})
        self.filtered_mock = self.filtered.start(); self.addCleanup(self.filtered.stop)
        # Every historical booking availability call is mocked as well.
        self.base_search = patch.object(base,'traiter_disponibilite_examen',return_value={'status':'NO_SLOTS','exam':{'exam_id':'EX001'},'slots':[],'answer':'Aucun créneau.'})
        self.base_search.start(); self.addCleanup(self.base_search.stop)
        self.base_date = patch.object(base,'rechercher_creneaux_par_date',return_value=[])
        self.base_date.start(); self.addCleanup(self.base_date.stop)
        self.base_check = patch.object(base,'verifier_disponibilite',return_value={'available':False,'status':'NO_SLOTS'})
        self.base_check.start(); self.addCleanup(self.base_check.stop)

    def tearDown(self):
        self.write.assert_not_called()

    def test_closed_date_and_after_followup(self):
        self.closure_mock.return_value={'status':'CENTER_CLOSED','reason':'Jour férié de test'}
        closed=self.agent._rechercher()
        self.assertEqual(closed['status'],'NO_SLOTS_ON_DATE')
        self.assertIn('Jour férié de test',closed['answer'])
        self.closure_mock.assert_called_once_with('2026-12-17')
        result=self.agent.repondre('Oui, donne-moi les dates disponibles après le jeudi 17 décembre.')
        self.assertEqual(result['status'],'DAYS_PROPOSED')
        self.assertEqual(result['dates'],['2026-12-18','2026-12-19','2026-12-21'])
        self.assertEqual(self.search_mock.call_args.kwargs['date_min'],'2026-12-18')
        self.assertEqual(self.agent.memoire.exam_id,'EX001')
        self.assertIsNone(self.agent.memoire.slot_id)

    def test_open_date_not_called_closed(self):
        result=self.agent._rechercher()
        self.assertEqual(result['status'],'NO_SLOTS_ON_DATE')
        self.assertNotIn('fermé',result['answer'])

    def test_relative_weekday_then_generic_slots(self):
        self.agent.repondre('Après le 17 décembre')
        r=self.agent.repondre('Oui, je veux les dates ultérieures que jeudi.')
        self.assertEqual(r['dates'][0],'2026-12-18')
        r=self.agent.repondre('Donne-moi les créneaux disponibles.')
        self.assertEqual(r['status'],'SLOTS_PROPOSED')
        self.assertTrue(all(s['slot_date']>='2026-12-18' for s in r['slots']))
        self.assertEqual(self.search_mock.call_args.kwargs['date_min'],'2026-12-18')

    def test_generic_after_real_no_slots(self):
        self.agent._rechercher()
        r=self.agent.repondre('Donne-moi les créneaux disponibles.')
        self.assertEqual(r['status'],'SLOTS_PROPOSED')
        self.assertEqual(self.search_mock.call_args.kwargs['date_min'],'2026-12-18')

    def test_first_within_window_never_books(self):
        self.agent.repondre('Après le 17 décembre')
        r=self.agent.repondre('Le premier créneau disponible')
        self.assertEqual(len(r['slots']),1)
        self.assertEqual(r['slots'][0]['slot_date'],'2026-12-18')
        self.assertEqual(self.agent.memoire.booking_state,'EXAM_CONFIRMED')
        self.assertIsNone(self.agent.memoire.slot_id)

    def test_select_offered_weekday_uses_right_date(self):
        self.agent.repondre('Dates disponibles après le 17 décembre')
        with patch.object(self.agent,'_rechercher',return_value={'status':'SLOTS_PROPOSED'}) as search:
            self.agent.repondre('vendredi')
            search.assert_called_once()
        self.assertEqual(self.agent.memoire.date,'2026-12-18')

    def test_preferences_preserved(self):
        self.agent.preferences.periode='APRES_MIDI'
        self.agent.preferences.excluded_weekdays={5,6}
        self.filtered_mock.side_effect=lambda *a,**kw: {'status':'SLOTS_FOUND','slots':[slot(9,kw['date'],'14:00')]}
        r=self.agent.repondre('Les dates disponibles après le 17 décembre')
        self.assertEqual(r['status'],'DAYS_PROPOSED')
        self.assertEqual(r['dates'],['2026-12-18','2026-12-21','2026-12-22'])
        self.assertTrue(all(call.kwargs['periode']=='APRES_MIDI' for call in self.filtered_mock.call_args_list))
        self.search_mock.assert_not_called()

    def test_empty_search_has_bounded_reply(self):
        self.search_mock.return_value=[]
        r=self.agent.repondre('Après le 17 décembre')
        self.assertEqual(r['status'],'NO_SLOTS')
        self.assertIn('18 décembre',r['answer'])
        self.assertIn('16 janvier',r['answer'])

    def test_bad_weekday_does_not_use_old_slot(self):
        self.agent.creneaux_proposes=[slot(3,'2026-12-17')]
        r=self.agent.repondre('Après le jeudi 18 décembre')
        self.assertEqual(r['status'],'DATE_PREFERENCE_REQUIRED')
        self.assertEqual(self.agent.creneaux_proposes,[])
        self.search_mock.assert_not_called()


class SafetyAndVoice(unittest.TestCase):
    def session(self, state='EXAM_CONFIRMED'):
        return {'booking':SimpleNamespace(memoire=SimpleNamespace(booking_state=state,exam_id='EX001')),
                '_wp2_stt_words':[{'word':'jeudi','probability':.4}]}

    def test_rephrased_audio_followup_clears_pending(self):
        session=self.session()
        session[KEY]={'text':'jeudi','day':'jeudi','period':None,'attempts':1}
        core=Mock(return_value='Disponibilités')
        text='Oui, donne-moi les dates disponibles après le jeudi 17 décembre.'
        self.assertEqual(confirmer_temporel(text,session,core,from_audio=True),'Disponibilités')
        core.assert_called_once_with(text,session)
        self.assertNotIn(KEY,session)
        self.assertTrue(session['_wp2_temporal_bypass'])

    def test_no_bypass_final_booking(self):
        session=self.session('AWAITING_CONFIRMATION')
        core=Mock()
        result=confirmer_temporel('Je veux jeudi',session,core,from_audio=True)
        core.assert_not_called()
        self.assertIn('jeudi',result)
        self.assertIn(KEY,session)

    def test_no_bypass_cancellation(self):
        session=self.session()
        session['cancellation']={'step':'DATE'}
        core=Mock()
        confirmer_temporel('Après jeudi',session,core,from_audio=True)
        core.assert_not_called()
        self.assertIn(KEY,session)

    def test_wp7_security_still_precedes_search(self):
        core=Mock(); predict=Mock(); session=self.session()
        with patch.object(wp7,'log'):
            result=wp7.turn('Douleur thoracique intense',session,core,predict,
                lambda text:{'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'})
        self.assertIn('urgence',result)
        core.assert_not_called(); predict.assert_not_called()
        self.assertEqual(wp7.state(session)['phase'],'TRANSFERRED')

    def test_full_relative_flow_does_not_transfer_with_neutral_wp5(self):
        agent=SmartBookingDialogue(allow_booking=True, booking_function=Mock(side_effect=AssertionError('write')))
        agent.memoire.booking_state='EXAM_CONFIRMED'; agent.memoire.exam_id='EX001'; agent.memoire.exam_name='Scanner thoracique'
        agent.memoire.date='2026-12-17'
        session={'booking':agent,'_wp2_stt_words':[{'word':'jeudi','probability':.4}]}
        def core(text,s):
            r=agent.repondre(text); s['_wp7_status']=r['status']; return r['answer']
        def wrapped(text,s): return confirmer_temporel(text,s,core,from_audio=True)
        with patch.object(wp7,'log'), patch.object(SmartBookingDialogue,'_today_tunis',return_value=TODAY), patch.object(smart,'rechercher_creneaux',return_value=[slot(5,'2026-12-18')]):
            for text in ('Oui, donne-moi les dates disponibles après le jeudi 17 décembre.', 'Oui, je veux les dates ultérieures que jeudi.', 'Donne-moi les créneaux disponibles.'):
                result=wp7.turn(text,session,wrapped,lambda t:{'frustration_detected':False,'frustration_score':0.0},lambda t:{'status':'CONTINUE','reason':'NO_RULE_MATCH'})
                self.assertIn('18 décembre',result)
                self.assertEqual(wp7.state(session)['phase'],'ACTIVE')
        agent.booking_function.assert_not_called()


if __name__=='__main__':
    unittest.main(verbosity=2)
