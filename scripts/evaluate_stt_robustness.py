"""WP2: reproduce acoustic variants and evaluate Whisper Medium offline."""
import csv
import json
import tempfile
import time
from pathlib import Path
import numpy as np
import soundfile as sf
from jiwer import process_words, process_characters
from scripts.test_audio_robustness import IDS, variants, decision
from scripts.test_audio_quality import analyse_audio
from scripts.evaluate_wp2 import normalize
from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/audio/evaluation'
OUT = ROOT / 'data/audio_benchmark'


def gate(prediction, logprob, no_speech):
    # Provisional heuristic, not a calibrated probability of correctness.
    if not prediction.strip():
        return 'REPEAT_EMPTY'
    if logprob is not None and logprob < -1.0:
        return 'REPEAT_LOW_CONFIDENCE'
    if no_speech is not None and no_speech > .6 and logprob is not None and logprob < -.7:
        return 'REPEAT_UNCERTAIN_SPEECH'
    return 'ACCEPT'


def main():
    with (DATA/'audio_manifest.csv').open(encoding='utf-8-sig', newline='') as f:
        refs = {r['audio_id']: r['text_fr'] for r in csv.DictReader(f)}
    model = WhisperModel('medium', device='cpu', compute_type='int8')
    rng = np.random.default_rng(42)
    rows = []
    with tempfile.TemporaryDirectory(prefix='medcall_stt_') as tmp:
        p = Path(tmp)/'test.wav'
        def run(aid, case, x, sr, snr=None):
            sf.write(p, x, sr, subtype='PCM_16')
            m = analyse_audio(p)
            acoustic = decision(m)
            reference = refs[aid] if aid != 'CTRL' else ''
            hyp, lp, ns, elapsed = '', None, None, None
            status = 'REJECT_ACOUSTIC'
            wer = cer = None
            if acoustic != 'REJECT':
                start = time.perf_counter()
                segments, _ = model.transcribe(str(p), language='fr', task='transcribe', beam_size=5, vad_filter=True, condition_on_previous_text=False)
                segments = list(segments)
                elapsed = time.perf_counter()-start
                hyp = ' '.join(s.text.strip() for s in segments).strip()
                lp = float(np.mean([s.avg_logprob for s in segments])) if segments else None
                ns = max((float(s.no_speech_prob) for s in segments), default=None)
                status = gate(hyp, lp, ns)
                if reference:
                    wer = process_words(normalize(reference), normalize(hyp)).wer
                    cer = process_characters(normalize(reference), normalize(hyp)).cer
            rows.append(dict(audio_id=aid, scenario=case, nominal_injected_snr_db=snr, acoustic_decision=acoustic, diagnostic=m['diagnostic'], reference=reference, prediction=hyp, wer=wer, cer=cer, avg_logprob=lp, no_speech_prob_max=ns, latency_seconds=elapsed, status=status))
            print(f'{aid:5} | {case:18} | {status:25} | {hyp}', flush=True)
        for aid in IDS:
            x,sr=sf.read(DATA/f'{aid}.wav',dtype='float32',always_2d=True)
            for case,y,snr in variants(x.mean(axis=1),sr,rng):
                run(aid,case,y,sr,snr)
        sr=16000
        run('CTRL','silence',np.zeros(sr*8),sr)
        run('CTRL','noise_only',rng.normal(0,.02,sr*8),sr)
    summary={}
    for case in dict.fromkeys(r['scenario'] for r in rows):
        subset=[r for r in rows if r['scenario']==case]
        scored=[r for r in subset if r['wer'] is not None]
        accepted=[r for r in scored if r['status']=='ACCEPT']
        summary[case]=dict(n=len(subset), stt_attempted=sum(r['latency_seconds'] is not None for r in subset), accepted=sum(r['status']=='ACCEPT' for r in subset), rejected_acoustic=sum(r['status']=='REJECT_ACOUSTIC' for r in subset), repeat_stt=sum(r['status'].startswith('REPEAT') for r in subset), wer_all_attempted=process_words([normalize(r['reference']) for r in scored],[normalize(r['prediction']) for r in scored]).wer if scored else None, wer_accepted=process_words([normalize(r['reference']) for r in accepted],[normalize(r['prediction']) for r in accepted]).wer if accepted else None, false_accept_no_speech=sum(r['audio_id']=='CTRL' and r['status']=='ACCEPT' for r in subset))
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'stt_robustness.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (OUT/'stt_robustness_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
