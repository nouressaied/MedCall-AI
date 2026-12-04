"""Compare production subprocess with persistent subprocess; no API/DB writes."""
import json, math, queue, statistics, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
TEXTS = ["Bonjour, comment puis-je vous aider ?", "Le centre est ouvert le samedi matin.", "Veuillez confirmer votre rendez-vous pour une IRM du genou.", "Je peux vous proposer un créneau vendredi à dix heures."]
ONCE = "import sys; from pathlib import Path; from src.audio.tts import generer_reponse_vocale; generer_reponse_vocale(Path(sys.argv[1]).read_text(encoding='utf-8'),sys.argv[2])"
WORKER = '''import sys,json,contextlib
with contextlib.redirect_stdout(sys.stderr):
    from src.audio.tts import generer_reponse_vocale
for line in sys.stdin:
    try:
        req=json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            generer_reponse_vocale(req['text'],req['path'])
        print(json.dumps({'ok':True}),flush=True)
    except Exception as e:
        print(json.dumps({'ok':False,'error':str(e)}),flush=True)
'''
def validate(path):
    raw=path.read_bytes()
    with wave.open(str(path),'rb') as w:
        assert w.getnframes()>0 and w.getframerate()>0
        return (w.getframerate(),w.getnchannels(),w.getsampwidth(),w.getnframes(),w.readframes(w.getnframes()))
def stats(rows):
    warm=sorted(rows[1:]);return dict(first_ms=rows[0],mean_ms=statistics.mean(warm),median_ms=statistics.median(warm),p95_ms=warm[math.ceil(.95*len(warm))-1],all_ms=rows)
def main():
    baseline=[]; candidate=[]; matches=0; expected=[]
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/'text.txt'; dst=Path(d)/'voice.wav'
        for i in range(21):
            src.write_text(TEXTS[i%4],encoding='utf-8');dst.unlink(missing_ok=True)
            t=time.perf_counter();subprocess.run([sys.executable,'-c',ONCE,str(src),str(dst)],cwd=ROOT,check=True,timeout=30,capture_output=True);dst.read_bytes();baseline.append((time.perf_counter()-t)*1000);expected.append(validate(dst))
        q=queue.Queue();start=time.perf_counter()
        with open(Path(d)/'worker.log','w+',encoding='utf-8') as err:
            p=subprocess.Popen([sys.executable,'-u','-c',WORKER],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',env={**__import__('os').environ,'PYTHONIOENCODING':'utf-8'})
            def reader():
                for line in p.stdout:q.put(line)
                q.put(None)
            threading.Thread(target=reader,daemon=True).start()
            try:
                for i in range(21):
                    dst.unlink(missing_ok=True);t=start if i==0 else time.perf_counter()
                    p.stdin.write(json.dumps({'text':TEXTS[i%4],'path':str(dst)})+'\n');p.stdin.flush()
                    line=q.get(timeout=30)
                    if line is None:raise RuntimeError('Worker terminated')
                    response=json.loads(line)
                    if not response['ok']:raise RuntimeError(response['error'])
                    dst.read_bytes();candidate.append((time.perf_counter()-t)*1000)
                    matches+=validate(dst)==expected[i]
            finally:
                p.kill();p.wait(timeout=5);p.stdin.close();p.stdout.close()
    a,b=stats(baseline),stats(candidate)
    result={'baseline':a,'persistent':b,'gain_percent':100*(1-b['mean_ms']/a['mean_ms']),'identical_pcm':matches,'valid_wav':42,'scope':'local subprocess round trip and WAV read; no browser; same synthesis function; COM voice still initialized per request'}
    out=ROOT/'results'/'tts_final'/f'worker_comparison_{time.time_ns()}.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));print(out)
if __name__=='__main__':main()
