"""MedCall-AI: benchmark STT offline, no application or SQLite imports."""
import argparse
import csv
import json
import re
import time
import unicodedata
from pathlib import Path
import numpy as np
import soundfile as sf
from jiwer import process_words, process_characters
from faster_whisper import WhisperModel


def normalize(s):
    s = unicodedata.normalize('NFC', s).casefold()
    return ' '.join(re.sub(r'[^\w\s]', ' ', s).split())


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--models', nargs='+', choices=['small','medium'], default=['small','medium'])
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    folder = root / 'data/audio/evaluation'
    with (folder/'audio_manifest.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 40 or len({r['audio_id'] for r in rows}) != 40:
        raise ValueError('40 annotations uniques attendues')
    files = []
    for r in rows:
        path = folder / Path(r['file']).name
        info = sf.info(str(path))
        if not normalize(r['text_fr']) or info.duration <= 0:
            raise ValueError(f"Audio ou référence invalide : {r['audio_id']}")
        files.append((r,path,info.duration))
    if len({path for _,path,_ in files}) != len(files):
        raise ValueError('Fichiers audio dupliqués dans le manifeste')
    out = root/'data/audio_benchmark'
    out.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for size in args.models:
        print(f'\n=== WHISPER {size.upper()} ===', flush=True)
        start = time.perf_counter()
        model = WhisperModel(size, device='cpu', compute_type='int8')
        load_seconds = time.perf_counter()-start
        details = []
        for i,(r,path,duration) in enumerate(files,1):
            start = time.perf_counter()
            segments, _ = model.transcribe(str(path),language='fr',task='transcribe',beam_size=5,vad_filter=True,condition_on_previous_text=False)
            segments = list(segments)
            elapsed = time.perf_counter()-start
            hyp = ' '.join(s.text.strip() for s in segments).strip()
            ref, pred = normalize(r['text_fr']), normalize(hyp)
            w = process_words(ref,pred)
            details.append(dict(audio_id=r['audio_id'],category=r['category'],reference=r['text_fr'],prediction=hyp,wer=w.wer,cer=process_characters(ref,pred).cer,exact_match=int(ref==pred),duration_seconds=duration,latency_seconds=elapsed,rtf=elapsed/duration,avg_logprob=float(np.mean([s.avg_logprob for s in segments])) if segments else None,no_speech_prob_max=max((s.no_speech_prob for s in segments),default=None)))
            print(f"[{i}/40] {r['audio_id']} WER={w.wer:.2%} | {elapsed:.2f}s",flush=True)
        refs=[normalize(d['reference']) for d in details]; preds=[normalize(d['prediction']) for d in details]
        lat=[d['latency_seconds'] for d in details]
        summary=dict(model=size,n=len(details),wer=process_words(refs,preds).wer,cer=process_characters(refs,preds).cer,exact_match=float(np.mean([d['exact_match'] for d in details])),mean_latency_seconds=float(np.mean(lat)),p95_latency_seconds=float(np.percentile(lat,95)),rtf=sum(lat)/sum(d['duration_seconds'] for d in details),model_load_seconds=load_seconds)
        with (out/f'whisper_{size}.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(details[0])); writer.writeheader(); writer.writerows(details)
        (out/f'whisper_{size}_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
        summaries[size]=summary
        print(json.dumps(summary,indent=2),flush=True)
        del model
    print('Résultats :',out)

if __name__=='__main__':
    main()
