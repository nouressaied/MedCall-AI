"""WP2 acoustic heuristics; not a calibrated SNR measurement."""
import numpy as np
import soundfile as sf

def analyse_audio(path):
    try:
        audio, sr = sf.read(path, dtype='float32', always_2d=True)
    except sf.LibsndfileError:
        from faster_whisper.audio import decode_audio
        sr = 16000
        audio = decode_audio(str(path), sampling_rate=sr).reshape(-1, 1)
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


def decision(m):
    flags = set(m['diagnostic'].split(';'))
    if flags & {'SILENCE_POSSIBLE', 'SATURATION_POSSIBLE', 'BRUIT_OU_SIGNAL_CONTINU_POSSIBLE'}:
        return 'REJECT'
    return 'STT' if m['diagnostic'] == 'OK' else 'STT_WITH_WARNING'
