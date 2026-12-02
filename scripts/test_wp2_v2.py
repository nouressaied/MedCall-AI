import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace
import numpy as np
import soundfile as sf
from src.audio import stt
from src.audio.audio_quality import analyse_audio, decision

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'x.wav'
    def write(self,x):
        sf.write(self.path,x,16000,subtype='PCM_16')
    def test_silence(self):
        self.write(np.zeros(128000))
        with patch.object(stt,'get_model') as m:
            r=stt.transcrire_audio(self.path); m.assert_not_called()
        self.assertEqual(r['status'],'REJECT_ACOUSTIC'); self.assertEqual(r['transcription'],'')
    def test_clipping(self):
        self.write(np.ones(128000)); self.assertEqual(decision(analyse_audio(self.path)),'REJECT')
    def test_noise(self):
        self.write(np.random.default_rng(42).normal(0,.02,128000)); self.assertEqual(decision(analyse_audio(self.path)),'REJECT')
    def test_quiet_short(self):
        x=np.zeros(128000); x[16000:32000]=.009*np.sin(np.arange(16000)*.1); self.write(x)
        self.assertEqual(decision(analyse_audio(self.path)),'STT_WITH_WARNING')
        model=Mock(); model.transcribe.return_value=([SimpleNamespace(text='Non, merci.',avg_logprob=-.63,no_speech_prob=.07)],None)
        with patch.object(stt,'get_model',return_value=model):
            self.assertEqual(stt.transcrire_audio(self.path)['transcription'],'Non, merci.')
    def test_gate(self):
        self.assertEqual(stt.gate('',None,None),'REPEAT_EMPTY')
        self.assertEqual(stt.gate('texte',-1.1,.1),'REPEAT_LOW_CONFIDENCE')
        self.assertEqual(stt.gate('texte',-.8,.7),'REPEAT_UNCERTAIN_SPEECH')
        self.assertEqual(stt.gate('texte',None,.1),'REPEAT_MISSING_CONFIDENCE')
    def test_rejected_hypothesis_not_returned(self):
        x=np.zeros(128000); x[16000:48000]=.03*np.sin(np.arange(32000)*.1); self.write(x)
        model=Mock(); model.transcribe.return_value=([SimpleNamespace(text='hallucination',avg_logprob=-1.2,no_speech_prob=.2)],None)
        with patch.object(stt,'get_model',return_value=model):
            r=stt.transcrire_audio(self.path)
        self.assertEqual(r['transcription'],''); self.assertEqual(r['status'],'REPEAT_LOW_CONFIDENCE')
if __name__=='__main__': unittest.main(verbosity=2)
