"""MedCall-AI: generation TTS et evaluation humaine, sans toucher a SQLite."""
import argparse
import csv
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'audio_benchmark' / 'tts'
PHRASES = [
 ('T01','accueil',"Bonjour, bienvenue au centre d'imagerie médicale MedCall. Comment puis-je vous aider ?"),
 ('T02','horaires',"Le centre est ouvert du lundi au vendredi de 08 h 00 à 18 h 00."),
 ('T03','adresse',"Notre centre se trouve au 15, avenue MedCall, Les Berges du Lac 2, Tunis."),
 ('T04','examen',"Vous souhaitez réserver une IRM du genou droit. Est-ce bien cela ?"),
 ('T05','examen',"Des créneaux sont disponibles pour une échographie thyroïdienne."),
 ('T06','disponibilite',"Pour un scanner thoracique, je vous propose le lundi 30 novembre 2026 à 09 h 30."),
 ('T07','confirmation',"Votre rendez-vous pour une radiographie de la hanche gauche est confirmé."),
 ('T08','repetition',"Je n'ai pas pu comprendre votre audio. Pouvez-vous répéter ?"),
 ('T09','transfert',"Votre demande nécessite une assistance humaine. Le transfert vers le secrétariat est simulé."),
 ('T10','securite',"Je ne peux pas évaluer votre situation médicale. En cas de danger immédiat, contactez les services d'urgence locaux."),
]
FIELDS = ['listener_id','audio_id','naturalite','intelligibilite','prononciation','commentaire']

def generate_one(aid, dest, meta):
    from src.audio.tts import initialiser_tts
    import soundfile as sf
    import numpy as np
    _, cat, phrase = next(r for r in PHRASES if r[0] == aid)
    start=time.perf_counter()
    engine=initialiser_tts()
    init=time.perf_counter()-start
    voice=str(engine.getProperty('voice'))
    start=time.perf_counter()
    engine.save_to_file(phrase,str(dest))
    engine.runAndWait()
    for _ in range(50):
        try:
            x,sr=sf.read(dest,dtype='float32')
            if len(x) and np.isfinite(x).all() and np.max(np.abs(x))>1e-5: break
        except (OSError, RuntimeError): pass
        time.sleep(.1)
    else: raise RuntimeError(f'Audio absent, vide ou illisible: {dest}')
    elapsed=time.perf_counter()-start
    row=dict(audio_id=aid,category=cat,text_fr=phrase,file=f'{aid}.wav',voice=voice,init_seconds=round(init,4),generation_seconds=round(elapsed,4),duration_seconds=round(len(x)/sr,4))
    meta.write_text(json.dumps(row,ensure_ascii=False),encoding='utf8')
    # The isolated process releases SAPI5 on exit; avoid a second engine loop.


def generate():
    OUT.mkdir(parents=True, exist_ok=True)
    rows=[]
    # Stage all outputs before replacing the existing evaluation files.
    with tempfile.TemporaryDirectory(prefix='tts_stage_',dir=OUT) as tmp:
        stage=Path(tmp)
        for aid,cat,phrase in PHRASES:
            p=stage/f'{aid}.wav'; meta=stage/f'{aid}.json'
            try:
                subprocess.run([sys.executable,'-m','scripts.evaluate_tts','--worker',aid,str(p),str(meta)],cwd=ROOT,check=True,timeout=60)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f'{aid}: moteur TTS bloque; delai de 60 s depasse') from None
            row=json.loads(meta.read_text(encoding='utf8'))
            rows.append(row)
            print(f"{aid}: {row['generation_seconds']:.3f} s de generation, {row['duration_seconds']:.2f} s audio",flush=True)
        for aid,_,_ in PHRASES:
            (stage/f'{aid}.wav').replace(OUT/f'{aid}.wav')
    with (OUT/'tts_manifest.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    p=OUT/'tts_ratings.csv'
    if not p.exists():
        with p.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
            for i in range(1,6):
                for aid,_,_ in PHRASES: w.writerow(dict(listener_id=f'L{i:02}',audio_id=aid))
    print('Audios et grille :',OUT)

def score():
    with (OUT/'tts_ratings.csv').open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    expected={(f'L{i:02}',a) for i in range(1,6) for a,_,_ in PHRASES}
    keys=[(r['listener_id'],r['audio_id']) for r in rows]
    if len(keys)!=50 or set(keys)!=expected: raise ValueError('50 couples auditeur/audio uniques attendus')
    metrics=FIELDS[2:5]
    for r in rows:
        for k in metrics:
            try: v=int(r[k])
            except (ValueError,TypeError): raise ValueError(f'Note manquante/invalide: {r["listener_id"]} {r["audio_id"]} {k}')
            if not 1<=v<=5: raise ValueError('Notes entieres de 1 a 5 attendues')
            r[k]=v
    with (OUT/'tts_manifest.csv').open(encoding='utf-8-sig',newline='') as f: manifest=list(csv.DictReader(f))
    result={'listeners':5,'audio_count':10,'ratings':50,'mos_naturalite':statistics.mean(r['naturalite'] for r in rows),'mean_intelligibilite':statistics.mean(r['intelligibilite'] for r in rows),'mean_prononciation':statistics.mean(r['prononciation'] for r in rows),'mean_generation_seconds':statistics.mean(float(r['generation_seconds']) for r in manifest),'mean_init_seconds':statistics.mean(float(r['init_seconds']) for r in manifest),'per_audio':{a:{k:statistics.mean(r[k] for r in rows if r['audio_id']==a) for k in metrics} for a,_,_ in PHRASES}}
    (OUT/'tts_summary.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,indent=2,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--score',action='store_true')
    parser.add_argument('--worker',nargs=3,metavar=('ID','WAV','JSON'),help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.worker:
        aid,wav,meta=args.worker
        generate_one(aid,Path(wav),Path(meta))
    elif args.score: score()
    else: generate()
