"""Contextual correction and voice-selection checks; no production DB or Windows COM required."""
import ast
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from scripts import test_conversation_v7 as prior
from src.agent.conversation_v3 import correction_target, new_booking_abandon
from src.agent import wp7
from src.audio import tts
from react_api.tts_worker import TTSWorker


class ConversationTests(unittest.TestCase):
    setUp = prior.Tests.setUp
    turn = prior.Tests.turn
    tearDown = prior.Tests.tearDown

    def test_family_of_name_corrections(self):
        for text in ('Tu t’es trompé de nom', 'Vous vous êtes trompée de prénom',
                     'Non, tu as mal interprété mon nom', 'J’ai donné le mauvais nom',
                     'Vous avez déformé mon prénom', 'Il y a une erreur sur mon nom',
                     'Je voudrais redonner mon nom', 'J’ai mal interprété mon nom',
                     'Ce n’est pas mon nom', 'Je me suis trompée de nom'):
            with self.subTest(text=text):
                self.assertEqual(correction_target(text), 'name')

    def test_unknown_error_asks_field(self):
        self.assertIn('Quelle information', self.turn('Vous avez mal entendu'))
        self.assertEqual(self.d.memoire.slot_id, 123)
        self.assertIn('clavier', self.turn('Mon nom'))
        self.assertIsNone(self.d.memoire.patient_name)

    def test_observed_stt_error_preserves_pending_booking(self):
        response = self.turn('Non, je me suis trempée de non.')
        self.assertIn('Quelle information', response)
        m = self.d.memoire
        self.assertEqual((m.booking_state, m.slot_id, m.patient_name, m.date, m.time),
                         ('AWAITING_CONFIRMATION', 123, 'Patient Fictif', '2026-12-08', '11:00'))
        self.pred.assert_not_called()
        self.assertIn('clavier', self.turn('Corriger mon nom'))
        self.assertEqual((m.booking_state, m.slot_id, m.patient_name), ('SLOT_SELECTED', 123, None))

    def test_plain_no_then_explicit_cancel(self):
        self.assertIn('Quelle information', self.turn('Non'))
        self.assertEqual(self.d.memoire.slot_id, 123)
        self.assertIn('aucun nouveau rendez-vous', self.turn('Annulez ma demande').lower())
        self.assertIsNone(self.s['booking'].memoire.slot_id)

    def test_unknown_correction_cannot_confirm_stale_booking(self):
        self.turn('Non, je me suis trempée de non')
        self.assertIn('Quelle information', self.turn('Oui je confirme'))
        self.assertEqual(self.d.memoire.slot_id, 123)

    def test_error_during_name_capture(self):
        m = self.d.memoire
        m.booking_state = 'SLOT_SELECTED'; m.patient_name = None
        self.assertIn('clavier', self.turn('Vous avez mal compris'))
        self.assertIsNone(m.patient_name)
        self.assertEqual(m.slot_id, 123)
        self.pred.assert_not_called()

    def test_existing_name_retry_preserves_reference(self):
        self.s['_existing_v4'] = {'step':'NAME', 'operation':'read','reference':20}
        self.assertIn('clavier', self.turn('Tu t’es trompé'))
        self.assertEqual(self.s['_existing_v4']['reference'],20)
        self.pred.assert_not_called()

    def test_explicit_anger_not_masked_by_negative(self):
        self.assertIn('secrétariat', self.turn('Non, vous êtes nul'))
        self.pred.assert_called_once()
        self.assertEqual(wp7.state(self.s)['phase'], 'OFFERED')

    def test_medical_priority(self):
        self.sec.return_value = {'status':'ESCALATE','reason':'POTENTIAL_EMERGENCY'}
        self.assertIn('urgence', self.turn('Non, je ne peux plus respirer'))
        self.assertEqual(wp7.state(self.s)['phase'],'TRANSFERRED')

    def test_cancel_is_explicit(self):
        for text in ('Annulez', 'Non, je souhaite annuler', 'Je préfère abandonner ma demande'):
            self.assertTrue(new_booking_abandon(text),text)
        for text in ('Non','Je ne veux pas annuler', 'Non je me suis trompée de nom'):
            self.assertFalse(new_booking_abandon(text),text)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.fr1 = Mock(Id='fr1'); self.fr1.GetAttribute.return_value='40c'; self.fr1.GetDescription.return_value='Français A'
        self.fr2 = Mock(Id='fr2'); self.fr2.GetAttribute.return_value='c0c'; self.fr2.GetDescription.return_value='Français B'
        self.en = Mock(Id='en'); self.en.GetAttribute.return_value='409'; self.en.GetDescription.return_value='English'
        self.tokens = SimpleNamespace(Count=3, Item=[self.en,self.fr1,self.fr2].__getitem__)
        self.voice = Mock(); self.stream = Mock()
        # Fake the late-bound Windows COM boundary only.
        import sys
        client = SimpleNamespace(CreateObject=lambda name: {'SAPI.SpVoice':self.voice,'SAPI.SpFileStream':self.stream}[name])
        p=patch.dict(sys.modules, {'comtypes':SimpleNamespace(client=client),'comtypes.client':client}); p.start();self.addCleanup(p.stop)
        p=patch.object(tts,'_sapi_tokens',return_value=self.tokens);p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'MEDCALL_TTS_VOICE':'','MEDCALL_TTS_RATE':'-2'});p.start();self.addCleanup(p.stop)

    def test_french_voice_list(self):
        self.assertEqual(tts.list_french_voices(),[{'id':'fr1','label':'Français A'},{'id':'fr2','label':'Français B'}])

    def test_selected_voice(self):
        tts.generer_wav_sapi5('Bonjour','test.wav',voice_id='fr2')
        self.assertIs(self.voice.Voice,self.fr2);self.assertEqual(self.voice.Rate,-2)
        self.voice.Speak.assert_called_once_with('Bonjour',0);self.stream.Close.assert_called_once()

    def test_default_voice(self):
        tts.generer_wav_sapi5('Bonjour','test.wav')
        self.assertIs(self.voice.Voice,self.fr1)

    def test_invalid_voice_does_not_synthesize(self):
        with self.assertRaises(ValueError):tts.generer_wav_sapi5('Bonjour','test.wav',voice_id='en')
        self.voice.Speak.assert_not_called()

    def test_environment_voice(self):
        with patch.dict(os.environ,{'MEDCALL_TTS_VOICE':'fr2','MEDCALL_TTS_RATE':'0'}):
            tts.generer_wav_sapi5('Bonjour','test.wav')
        self.assertIs(self.voice.Voice,self.fr2);self.assertEqual(self.voice.Rate,0)

    def test_worker_forwards_voice_selection(self):
        import sys
        fake = '''import sys,json,wave
for line in sys.stdin:
 r=json.loads(line)
 with wave.open(r['path'],'wb') as w:
  w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes((r.get('voice_id') or 'default').encode().ljust(32,b' '))
 print(json.dumps({'ok':True}),flush=True)
'''
        worker=TTSWorker([sys.executable,'-u','-c',fake]);self.addCleanup(worker.close)
        a=worker.synthesize('Bonjour',voice_id='fr1');pid=worker.process.pid
        b=worker.synthesize('Bonjour',voice_id='fr2')
        self.assertNotEqual(a,b);self.assertEqual(worker.process.pid,pid)
        self.assertEqual(a,worker.synthesize('Bonjour',voice_id='fr1'))

    def test_session_api_rejects_unlisted_voice(self):
        from threading import RLock
        from time import monotonic
        from uuid import uuid4
        tree=ast.parse((Path(__file__).resolve().parents[1]/'react_api/main.py').read_text(encoding='utf-8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='create')
        fn.decorator_list=[]
        for arg in fn.args.args:arg.annotation=None
        calls={}
        class HTTPError(Exception):pass
        ns={'CALLS':calls,'LOCK':RLock(),'monotonic':monotonic,'uuid4':uuid4,
            'Call':lambda voice_id=None:SimpleNamespace(voice_id=voice_id,touched=monotonic()),
            'voices':lambda:{'voices':[{'id':'fr1','label':'A'}]},'HTTPException':HTTPError,
            'WELCOME':'Bonjour','reply':lambda c,t:'reply'}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'<create endpoint>','exec'),ns)
        with self.assertRaises(HTTPError):ns['create'](SimpleNamespace(voice_id='en'))
        self.assertEqual(calls,{})
        response=ns['create'](SimpleNamespace(voice_id='fr1'))
        self.assertEqual(calls[response['session_id']].voice_id,'fr1')
        response=ns['create']()
        self.assertIsNone(calls[response['session_id']].voice_id)

if __name__=='__main__':unittest.main(verbosity=2)
