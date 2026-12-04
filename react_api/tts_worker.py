"""Serialized local TTS subprocess. Same production synthesis; no persistent audio storage."""
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
WORKER = '''import sys,json,contextlib
with contextlib.redirect_stdout(sys.stderr):
    from src.audio.tts import generer_reponse_vocale
for line in sys.stdin:
    try:
        req=json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            generer_reponse_vocale(req['text'],req['path'], voice_id=req.get('voice_id'))
        print(json.dumps({'ok':True}),flush=True)
    except Exception:
        print(json.dumps({'ok':False}),flush=True)
'''

class TTSWorker:
    def __init__(self, command=None):
        self.command = command or [sys.executable, '-u', '-c', WORKER]
        self.lock = threading.Lock()
        self.process = None
        self.responses = None

    def _start(self):
        self._stop()
        p = subprocess.Popen(self.command, cwd=ROOT, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True, encoding='utf-8',
                             env={**os.environ, 'PYTHONIOENCODING':'utf-8'})
        q = queue.Queue()
        self.process, self.responses = p, q
        def reader():
            try:
                for line in p.stdout:
                    q.put(line)
            finally:
                q.put(None)
        threading.Thread(target=reader, daemon=True).start()

    def _stop(self):
        p, self.process = self.process, None
        self.responses = None
        if p is not None:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)
            p.stdin.close()
            p.stdout.close()

    def close(self):
        with self.lock:
            self._stop()

    def synthesize(self, text, timeout=30, *, voice_id=None):
        deadline = monotonic() + timeout
        if not self.lock.acquire(timeout=timeout):
            raise TimeoutError('TTS queue timeout')
        try:
            if self.process is None or self.process.poll() is not None:
                self._start()
            with TemporaryDirectory() as d:
                path = Path(d)/'voice.wav'
                try:
                    self.process.stdin.write(json.dumps({'text':text,'path':str(path),'voice_id':voice_id})+'\n')
                    self.process.stdin.flush()
                    line = self.responses.get(timeout=max(0, deadline-monotonic()))
                    if line is None or not json.loads(line).get('ok'):
                        raise RuntimeError('TTS worker failed')
                    raw = path.read_bytes()
                    if len(raw) < 44 or raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
                        raise RuntimeError('Invalid WAV')
                    return raw
                except Exception:
                    self._stop()  # Never reuse a stream after failure/timeout.
                    raise
        finally:
            self.lock.release()
