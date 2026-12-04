"""Contextual weekday replies. Real booking logic, mocked calendar and models."""
import unittest
from datetime import date
from unittest.mock import Mock
from scripts import test_conversation_v12 as baseline
from scripts.test_conversation_v3 import dialogue, load_core
from src.agent.conversation_v3 import offered_weekday_reply, simple_calendar_reply
from src.agent import wp7
from src.audio.temporal_confirmation import confirmer_temporel

POSITIVE = ['Mercredi', 'Le mercredi est parfait', "J'ai dit le mercredi", 'Mercredi me convient', "Mercredi m'arrange", 'Mercredi serait idéal', 'Je préfère mercredi', 'Je voudrais venir mercredi', 'Pour moi mercredi', 'Mercredi pour moi', 'Mercredi ça me va', 'Mercredi est très bien pour moi', 'Oui mercredi', 'D’accord mercredi', 'Plutôt mercredi', 'Mercredi, si possible', 'Mercredi s’il vous plaît', 'Je voulais dire mercredi', 'Mercredi me conviendrait', 'Mercredi est idéal', 'Je choisis mercredi', 'Mercredi me convient parfaitement', 'Mercredi c’est parfait', 'Mercredi serait parfait']
NEGATIVE = ['Pas mercredi', 'Mercredi ou jeudi', 'Mercredi sauf le matin', 'Mercredi mais vous êtes nul', 'Mercredi je ne peux plus respirer', 'Mercredi est parfait pour mon diagnostic', 'Est-ce que mercredi est parfait ?', 'Je ne veux pas mercredi', 'Annulez mercredi', 'Mercredi ou le troisième', 'Mercredi je veux parler à un humain', 'Mercredi est parfait mais je veux annuler']

class V13(baseline.V12):
    def test_grammar_positive_and_negative(self):
        for text in POSITIVE:
            with self.subTest(text=text):
                self.assertEqual(offered_weekday_reply(text),'mercredi')
                self.assertTrue(simple_calendar_reply(text,0,6))
        for text in NEGATIVE:
            with self.subTest(text=text):
                self.assertIsNone(offered_weekday_reply(text))
                self.assertFalse(simple_calendar_reply(text,0,6))

    def offered(self):
        self.d.memoire.booking_state='EXAM_CONFIRMED'
        self.d.memoire.date=self.d.memoire.time=self.d.memoire.slot_id=None
        self.d.preferences.date=None
        self.d.creneaux_proposes.clear()
        self.d._relative_exam_id=self.d.memoire.exam_id
        self.d._offered_days=tuple(date(2026,12,i) for i in range(7,13))

    def call(self,text, session, safety=None):
        pred=Mock(return_value={'frustration_detected':True,'frustration_score':.3529})
        def core(t,s):return self.execute(t)['answer']
        reply=wp7.turn(text,session,lambda t,s:confirmer_temporel(t,s,core,from_audio=True),pred,safety or (lambda _: {'status':'CONTINUE'}))
        return reply,pred

    def test_contextual_pipeline_variants(self):
        for t in POSITIVE:
            with self.subTest(text=t):
                self.offered();s={'booking':self.d}
                reply,pred=self.call(t,s)
                pred.assert_called_once_with(t)
                self.assertIn('mercredi 9 décembre',reply)
                self.assertEqual(self.d.memoire.date,'2026-12-09')
                self.assertEqual(wp7.state(s)['phase'],'ACTIVE')
                self.assertTrue(s['_wp5_last']['contextual_override'])

    def test_resume_direct_day_after_offer(self):
        self.offered();s={'booking':self.d};wp7.state(s)['phase']='OFFERED'
        reply,_=self.call('Le mercredi est parfait',s)
        self.assertIn('mercredi 9 décembre',reply)
        self.assertEqual(wp7.state(s)['phase'],'ACTIVE')

    def test_unavailable_and_ambiguous_weekday(self):
        for days in [(date(2026,12,7),date(2026,12,8)),(date(2026,12,9),date(2026,12,16))]:
            self.offered();self.d._offered_days=days
            self.assertEqual(self.execute('Le mercredi est parfait')['status'],'DATE_PREFERENCE_REQUIRED')
            self.assertIsNone(self.d.memoire.date)
        self.search.assert_not_called()

    def test_low_confidence(self):
        self.offered();s={'booking':self.d,'_wp2_stt_words':[{'word':'mercredi','probability':.45}]}
        reply,_=self.call('Le mercredi est parfait',s)
        self.assertIn('Vous avez bien dit mercredi',reply)
        self.assertIsNone(self.d.memoire.date);self.search.assert_not_called()
        reply,_=self.call('Oui',s)
        self.assertIn('mercredi 9 décembre',reply)

    def test_safety_and_real_frustration(self):
        self.offered();s={'booking':self.d}
        reply,pred=self.call('Mercredi, je ne peux plus respirer',s,lambda _: {'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'})
        self.assertIn('urgence',reply);pred.assert_not_called()
        self.offered();s={'booking':self.d}
        reply,_=self.call('Mercredi mais vous êtes nul',s)
        self.assertIn('secrétariat',reply);self.assertEqual(wp7.state(s)['phase'],'OFFERED')
        self.search.assert_not_called()

    def test_period_and_hour_preserved(self):
        self.offered()
        self.assertEqual(offered_weekday_reply('Mercredi après-midi est parfait'),'mercredi apres midi')
        self.execute('Mercredi après-midi est parfait')
        self.assertEqual(self.search.call_args.kwargs['periode'],'APRES_MIDI')
        self.offered()
        self.execute('Mercredi à 11 heures me convient')
        self.assertEqual(self.search.call_args.kwargs['apres'],'11:00')
        self.assertEqual(self.search.call_args.kwargs['avant'],'11:00')

    def test_real_app_routing_with_mocked_boundaries(self):
        self.offered();s={'booking':self.d,'cancellation':None,'booking_clarification_pending':False}
        ns=load_core();core=ns['traiter_message']
        pred=Mock(return_value={'frustration_detected':True,'frustration_score':.3364})
        reply=wp7.turn('Le mercredi est parfait',s,lambda t,s:confirmer_temporel(t,s,core,from_audio=True),pred,lambda _: {'status':'CONTINUE'})
        self.assertIn('mercredi 9 décembre',reply)
        ns['classifier_intention'].assert_not_called()
        pred.assert_called_once()
        self.assertTrue(s['_wp5_last']['contextual_override'])

    def test_not_a_generic_weekday_override(self):
        self.offered();self.d._relative_exam_id='OTHER'
        self.assertFalse(wp7.is_business_confirmation('Le mercredi est parfait',{'booking':self.d}))
        self.offered();self.d.memoire.booking_state='AWAITING_CONFIRMATION'
        self.assertFalse(wp7.is_business_confirmation('Le mercredi est parfait',{'booking':self.d}))

if __name__=='__main__': unittest.main(verbosity=2)
