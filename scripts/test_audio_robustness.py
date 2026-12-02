"""WP2: stress tests acoustiques, sans modifier les audios originaux."""
import csv
import tempfile
from pathlib import Path
import numpy as np
import soundfile as sf
from scripts.test_audio_quality import analyse_audio

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/audio/evaluation'
OUT = ROOT / 'data/audio_benchmark/audio_robustness.csv'
IDS = ('H003', 'H025', 'H035', 'H039', 'H040')


def decision(m):
    flags = m['diagnostic'].split(';')
    if 'SILENCE_POSSIBLE' in flags or 'SATURATION_POSSIBLE' in flags:
        return 'REJECT'
    if m['diagnostic'] != 'OK':
        return 'STT_WITH_WARNING'
    return 'STT'


def variants(x, sr, rng):
    yield 'clean', x, None
    yield 'quiet_minus_12db', x * 10**(-12/20), None
    frame = max(1, int(sr*.025))
    frames = x[:len(x)//frame*frame].reshape(-1,frame)
    power = np.mean(frames**2, axis=1)
    active_power = float(np.mean(power[power >= np.percentile(power, 90)]))
    for snr in (15, 5, 0):
        noise = rng.normal(0, 1, x.shape)
        noise *= np.sqrt(active_power / max(np.mean(noise**2), 1e-20)) * 10**(-snr/20)
        yield f'noise_{snr}db', np.clip(x+noise,-1,1), snr
    yield 'heavy_clipping', np.clip(x*1000,-1,1), None


def main():
    rng = np.random.default_rng(42)
    rows=[]
    with tempfile.TemporaryDirectory(prefix='medcall_wp2_') as tmp:
        p=Path(tmp)/'test.wav'
        def run(audio_id, case, x, sr, snr=None):
            sf.write(p,x,sr,subtype='PCM_16')
            m=analyse_audio(p)
            row=dict(audio_id=audio_id,scenario=case,nominal_injected_snr_db=snr,**m,decision=decision(m))
            rows.append(row)
            print(f"{audio_id:5} | {case:18} | {m['diagnostic']:40} | {row['decision']}")
        for aid in IDS:
            x,sr=sf.read(DATA/f'{aid}.wav',dtype='float32',always_2d=True)
            x=x.mean(axis=1)
            if len(x)<sr*.025: raise ValueError(f'Audio trop court: {aid}')
            for case,y,snr in variants(x,sr,rng): run(aid,case,y,sr,snr)
        sr=16000
        run('CTRL','silence',np.zeros(sr*8),sr)
        run('CTRL','noise_only',rng.normal(0,.02,sr*8),sr)
    OUT.parent.mkdir(parents=True,exist_ok=True)
    with OUT.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print('\nBILAN (decisions provisoires, pas de validation STT)')
    for case in dict.fromkeys(r['scenario'] for r in rows):
        subset=[r for r in rows if r['scenario']==case]
        print(case, {d:sum(r['decision']==d for r in subset) for d in ('STT','STT_WITH_WARNING','REJECT')})
    print(f'{len(rows)} cas ; CSV : {OUT}')

if __name__=='__main__': main()
