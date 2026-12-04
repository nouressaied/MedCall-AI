"""Persistent local Piper with independent SAPI fallback and explicit engine selection."""
import os
from pathlib import Path
from react_api.tts_worker import TTSWorker

ROOT = Path(__file__).resolve().parents[1]
PIPER_ID = 'piper:fr_FR-siwis-medium'
MODEL = ROOT / 'models/piper/fr_FR-siwis-medium.onnx'
PYTHON = ROOT / '.venv-tts/Scripts/python.exe'


def available():
    return PYTHON.is_file() and MODEL.is_file() and MODEL.with_suffix('.onnx.json').is_file()


def wants_piper(voice_id):
    return voice_id == PIPER_ID or (not voice_id and os.getenv('MEDCALL_TTS_ENGINE', 'piper') == 'piper')


class VoiceBackend:
    def __init__(self):
        self.piper = TTSWorker([str(PYTHON), '-u', '-m', 'react_api.piper_process', str(MODEL)])

    def synthesize(self, text):
        return self.piper.synthesize(text, timeout=5)

    def close(self):
        self.piper.close()
