"""Diagnostic acoustique non destructif du dataset MedCall-AI."""
import csv
from pathlib import Path
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/audio/evaluation'
OUT = ROOT / 'data/audio_benchmark/audio_quality.csv'


def analyse_audio(path):
    audio, sr = sf.read(path, dtype='float32', always_2d=True)
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError('Audio vide ou invalide')
    x = audio.mean(axis=1)
    def db(v):
        return float(20 * np.log10(max(float(v), 1e-9)))
    frame = max(1, int(sr * .025))
    chunks = [x[i:i+frame] for i in range(0, len(x), frame)]
    levels = np.array([db(np.sqrt(np.mean(c*c))) for c in chunks])
    high, low = np.percentile(levels, [95, 20])
    rms = db(np.sqrt(np.mean(x*x)))
    peak = db(np.max(np.abs(audio)))
    clipping = float(np.mean(np.abs(audio) >= .999))
    active = float(np.mean(levels > max(-50, high-25))) * len(x)/sr
    # Contrast between loud and quiet frames, NOT a calibrated physical SNR.
    proxy = float(high-low) if low > -100 else None
    flags = []
    if peak < -45 or active < .10: flags.append('SILENCE_POSSIBLE')
    if clipping >= .01: flags.append('SATURATION_POSSIBLE')
    if rms < -40: flags.append('NIVEAU_FAIBLE')
    if proxy is not None and proxy < 10: flags.append('BRUIT_OU_SIGNAL_CONTINU_POSSIBLE')
    return dict(duration_seconds=round(len(x)/sr,3), sample_rate=sr, rms_dbfs=round(rms,2), peak_dbfs=round(peak,2), clipping_percent=round(clipping*100,4), active_seconds_estimated=round(active,3), snr_proxy_db=round(proxy,2) if proxy is not None else '', diagnostic=';'.join(flags) or 'OK')


def main():
    with (DATA/'audio_manifest.csv').open(encoding='utf-8-sig', newline='') as f:
        manifest = list(csv.DictReader(f))
    if not manifest: raise ValueError('Manifeste vide')
    rows = []
    for r in manifest:
        result = analyse_audio(DATA / Path(r['file']).name)
        row = dict(audio_id=r['audio_id'], category=r['category'], **result)
        rows.append(row)
        print(f"{row['audio_id']} | RMS={row['rms_dbfs']} dBFS | contraste={row['snr_proxy_db']} dB | actif={row['active_seconds_estimated']} s | {row['diagnostic']}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open('w', encoding='utf-8-sig', newline='') as f:
        writer=csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    print(f"\n{len(rows)} audios analyses ; {sum(r['diagnostic']=='OK' for r in rows)} sans alerte provisoire.")
    print(f'Resultats : {OUT}')

if __name__ == '__main__': main()
