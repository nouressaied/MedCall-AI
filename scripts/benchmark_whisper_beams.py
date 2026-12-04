"""Paired benchmark on existing audio manifest; production STT, no DB writes."""
import csv, json, re, time, unicodedata, random, statistics
from pathlib import Path
from jiwer import wer, cer
from src.audio import stt

def norm(s):
    return " ".join(re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFKC",s.lower())).split())

def main():
    root=Path("data/audio/evaluation")
    with (root/"audio_manifest.csv").open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    assert rows and all((root/r["file"]).is_file() for r in rows)
    # Warm all configurations, then alternate order deterministically per audio.
    for beam in (1,3,5):
        stt.transcrire_audio(root/rows[0]["file"],beam_size=beam)
    details=[]; rng=random.Random(42)
    for i,r in enumerate(rows):
        order=[1,3,5]; rng.shuffle(order)
        for beam in order:
            t=time.perf_counter(); result=stt.transcrire_audio(root/r["file"],beam_size=beam); ms=(time.perf_counter()-t)*1000
            details.append(dict(id=i,beam=beam,reference=r["text_fr"],prediction=result["transcription"],raw=result["transcription_originale"],status=result["status"],ms=ms,gpu_disabled=stt._GPU_DISABLED))
        print(f"{i+1}/{len(rows)}",flush=True)
    summary={}
    for beam in (1,3,5):
        d=[r for r in details if r["beam"]==beam]; times=sorted(r["ms"] for r in d)
        refs=[norm(r["reference"]) for r in d]; hyps=[norm(r["prediction"]) for r in d]
        summary[beam]=dict(n=len(d),wer=wer(refs,hyps),cer=cer(refs,hyps),accepted=sum(r["status"]=="ACCEPT" for r in d),exact=sum(a==b for a,b in zip(refs,hyps)),mean_ms=statistics.mean(times),median_ms=statistics.median(times),p95_ms=times[max(0,__import__('math').ceil(.95*len(times))-1)])
    out=Path("results/whisper_beams")/str(time.time_ns());out.mkdir(parents=True)
    (out/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    with (out/"details.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(details[0]));w.writeheader();w.writerows(details)
    print(json.dumps(summary,indent=2));print(out)
if __name__=="__main__": main()
