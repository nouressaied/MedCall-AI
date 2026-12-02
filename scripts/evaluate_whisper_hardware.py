import os
import csv
import gc
import json
import time
import re
import unicodedata
from pathlib import Path

import numpy as np
from jiwer import wer, cer

ROOT = Path(__file__).resolve().parents[1]

dll_handles = []

for folder in {
    p.parent.resolve()
    for p in (ROOT / ".venv/Lib/site-packages/nvidia").rglob("*.dll")
}:
    dll_handles.append(os.add_dll_directory(str(folder)))

from faster_whisper import WhisperModel
from src.audio.stt import MEDICAL_PROMPT, MEDICAL_HOTWORDS, gate
from src.audio.audio_quality import analyse_audio, decision

AUDIO = ROOT / "data/audio/evaluation"
OUT = ROOT / "data/audio_benchmark/hardware"
OUT.mkdir(parents=True, exist_ok=True)

CONFIGS = [
    ("CPU_INT8", "cpu", "int8"),
    ("GPU_INT8_FLOAT16", "cuda", "int8_float16"),
    ("GPU_FLOAT16", "cuda", "float16"),
]

OPTIONS = dict(
    language="fr",
    task="transcribe",
    beam_size=5,
    vad_filter=True,
    condition_on_previous_text=False,
    initial_prompt=MEDICAL_PROMPT,
    hotwords=MEDICAL_HOTWORDS
)

def normalize(text):
    text = unicodedata.normalize("NFKC", text.lower())
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())

with (AUDIO / "audio_manifest.csv").open(
    encoding="utf-8-sig", newline=""
) as f:
    dataset = list(csv.DictReader(f))

summaries = []

for name, device, compute in CONFIGS:

    print("\n==========", name, "==========")
    model = None

    try:
        start = time.perf_counter()

        model = WhisperModel(
            "medium",
            device=device,
            compute_type=compute
        )

        load_time = time.perf_counter() - start

        # Warm-up non inclus dans les mesures.
        segments, _ = model.transcribe(
            str(AUDIO / dataset[0]["file"]),
            **OPTIONS
        )
        list(segments)

        results = []

        for row in dataset:

            path = AUDIO / row["file"]
            start = time.perf_counter()

            quality = decision(analyse_audio(path))
            prediction = ""
            status = "REJECT_ACOUSTIC"

            if quality != "REJECT":

                segments, _ = model.transcribe(
                    str(path), **OPTIONS
                )

                segments = list(segments)

                raw = " ".join(
                    s.text.strip() for s in segments
                ).strip()

                lp = (
                    sum(s.avg_logprob for s in segments)
                    / len(segments)
                    if segments else None
                )

                ns = max(
                    (s.no_speech_prob for s in segments),
                    default=None
                )

                status = gate(raw, lp, ns)

                if status == "ACCEPT":
                    prediction = raw

            elapsed = time.perf_counter() - start

            ref = normalize(row["text_fr"])
            hyp = normalize(prediction)

            results.append({
                "audio_id": row["audio_id"],
                "reference": row["text_fr"],
                "prediction": prediction,
                "status": status,
                "wer": round(wer(ref, hyp), 4),
                "exact": int(ref == hyp),
                "latency_seconds": round(elapsed, 4)
            })

            print(
                row["audio_id"],
                "|", status,
                "|", round(elapsed, 3), "s",
                "|", prediction
            )

        refs = [normalize(r["reference"]) for r in results]
        hyps = [normalize(r["prediction"]) for r in results]
        times = [r["latency_seconds"] for r in results]

        summary = {
            "configuration": name,
            "audio_count": len(results),
            "load_seconds": round(load_time, 4),
            "wer_percent": round(100 * wer(refs, hyps), 2),
            "cer_percent": round(100 * cer(refs, hyps), 2),
            "exact_percent": round(
                100 * np.mean([r["exact"] for r in results]), 2
            ),
            "accepted": sum(
                r["status"] == "ACCEPT" for r in results
            ),
            "mean_latency": round(float(np.mean(times)), 4),
            "median_latency": round(float(np.median(times)), 4),
            "p95_latency": round(float(np.percentile(times, 95)), 4)
        }

        with (OUT / f"{name}.csv").open(
            "w", encoding="utf-8", newline=""
        ) as f:
            writer = csv.DictWriter(
                f, fieldnames=list(results[0])
            )
            writer.writeheader()
            writer.writerows(results)

        summaries.append(summary)

        print(json.dumps(summary, indent=2))

    except Exception as exc:
        print("ERREUR :", name, str(exc))
        summaries.append({
            "configuration": name,
            "error": str(exc)
        })

    finally:
        del model
        gc.collect()

    (OUT / "comparison.json").write_text(
        json.dumps(summaries, indent=2),
        encoding="utf-8"
    )

print("\n========== COMPARAISON FINALE ==========")
print(json.dumps(summaries, indent=2))
