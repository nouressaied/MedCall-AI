"""Local Piper worker, launched using the separate .venv-tts interpreter."""
import contextlib
import json
import sys
import wave
from pathlib import Path


def run(model):
    with contextlib.redirect_stdout(sys.stderr):
        from piper_tts import PiperVoice
        voice = PiperVoice.load(Path(model), use_cuda=False)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                with wave.open(req['path'], 'wb') as wav:
                    voice.synthesize_wav(req['text'], wav)
            print(json.dumps({'ok': True}), flush=True)
        except Exception:
            print(json.dumps({'ok': False}), flush=True)


if __name__ == '__main__':
    run(sys.argv[1])
