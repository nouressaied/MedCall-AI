"""Corpus fictif de réponses humaines, sans modification de la sécurité MedCall."""
import csv
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/preexam_calibration'
RATE = 16000
GROUPS = {
    'negative': ('neg', ['Non.', "Non, j’en ai pas.", "Non, j’en ai aucune.", 'Non, rien à signaler.', 'Non, je ne porte pas de stimulateur.', 'Je n’ai rien à signaler.']),
    'positive': ('pos', ['Oui.', 'Oui, effectivement.', 'Oui, je porte un stimulateur cardiaque.', 'Oui, j’ai quelque chose à signaler.']),
    'ambiguous': ('amb', ['Je ne sais pas.', 'Je ne suis pas certaine.', 'Non, mais je porte un stimulateur cardiaque.', 'Peut-être.', 'Non, enfin oui.']),
}
ITEMS = [(f'{group}/{prefix}_{i:02}.wav', group, phrase) for group,(prefix,phrases) in GROUPS.items() for i,phrase in enumerate(phrases,1)]
FIELDS = ['file','label','reference','source','duration_seconds']

def save_manifest(rows):
    tmp = OUT / 'manifest.tmp'
    with tmp.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader(); w.writerows(rows[k] for k in sorted(rows))
    tmp.replace(OUT / 'manifest.csv')

def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    for group in GROUPS: (OUT/group).mkdir(exist_ok=True)
    manifest = OUT / 'manifest.csv'
    rows = {}
    if manifest.exists():
        with manifest.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDS: raise SystemExit('Manifest incompatible, aucune suppression.')
            rows = {r['file']:r for r in reader}
    known = {x[0] for x in ITEMS}
    if any(k not in known or r['source'] not in ('synthetic_espeak_fr','human_01') for k,r in rows.items()):
        raise SystemExit('Manifest inattendu : aucune suppression.')
    synth = [k for k,r in rows.items() if r['source']=='synthetic_espeak_fr']
    for k in known:
        if (OUT/k).exists() and k not in rows: raise SystemExit(f'Fichier non annoté : {k}. Aucun fichier supprimé.')
    if synth:
        backup = ROOT / 'data/preexam_calibration_archive' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        backup.mkdir(parents=True)
        shutil.copy2(manifest, backup/'manifest.csv')
        for name in ('evaluation_stt.csv','README.txt'):
            p=OUT/name
            if p.exists(): shutil.move(str(p),str(backup/name))
        for k in synth:
            p=OUT/k
            if p.exists():
                dest=backup/k; dest.parent.mkdir(parents=True,exist_ok=True); shutil.move(str(p),str(dest))
            rows.pop(k)
        save_manifest(rows)
        print('Audios synthétiques retirés du corpus actif. Sauvegarde :',backup)
    return rows

def main():
    import sounddevice as sd
    import soundfile as sf
    import numpy as np
    sd.check_input_settings(channels=1, dtype='float32', samplerate=RATE)
    rows=prepare()
    for i,(rel,group,phrase) in enumerate(ITEMS,1):
        path=OUT/rel
        if rel in rows and path.exists(): continue
        print(f'\n[{i}/15] {group} — {path.name}\nPhrase fictive : {phrase}')
        while True:
            cmd=input('Entrée pour enregistrer, q pour quitter : ').strip().lower()
            if cmd=='q': return
            if cmd: continue
            chunks=[]; flags=[]
            def callback(indata, frames, time, status):
                if status: flags.append(str(status))
                chunks.append(indata.copy())
            print('Parlez maintenant, puis appuyez sur Entrée pour arrêter.')
            with sd.InputStream(samplerate=RATE,channels=1,dtype='float32',callback=callback):
                input()
            if not chunks: print('Aucun audio capturé.'); continue
            audio=np.concatenate(chunks,axis=0)
            if flags or len(audio)<RATE*0.25 or np.max(np.abs(audio))<0.001:
                print('Signal trop court/faible ou incident audio. Recommencez.'); continue
            while True:
                cmd=input('e = écouter, r = refaire, v = valider, q = quitter : ').strip().lower()
                if cmd=='e': sd.play(audio,RATE); sd.wait()
                elif cmd in ('r','v','q'): break
            if cmd=='q': return
            if cmd=='r': continue
            if input('Phrase lue exactement ? Entrée = oui, r = refaire : ').strip(): continue
            tmp=path.with_suffix('.tmp.wav')
            sf.write(str(tmp),audio,RATE,subtype='PCM_16'); tmp.replace(path)
            rows[rel]=dict(file=rel,label=group,reference=phrase,source='human_01',duration_seconds=round(len(audio)/RATE,3))
            save_manifest(rows)
            print('Enregistré :',path)
            break
    print('\nTerminé :',len(rows),'/15 audios humains annotés.')

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('\nArrêt. Les enregistrements validés sont conservés.')
