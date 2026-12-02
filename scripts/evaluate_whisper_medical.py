import csv
import json
import re
import time
import unicodedata
from pathlib import Path

from jiwer import wer, cer
from src.audio.stt import get_model, gate
from src.audio.audio_quality import analyse_audio, decision

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "data/audio/evaluation"
MANIFEST = AUDIO / "audio_manifest.csv"
OUT = ROOT / "data/audio_benchmark/medical_context"
OUT.mkdir(parents=True, exist_ok=True)

PROMPT = (
    "Conversation en francais dans un centre d'imagerie medicale. "
    "Prise de rendez-vous, horaires, disponibilites et examens : "
    "IRM, scanner, radiographie, echographie."
)

HOTWORDS = (
    "IRM, scanner, radiographie, echographie, genou, epaule, "
    "cheville, hanche, poignet, coude, avant-bras, rachis, "
    "cervical, lombaire, thoracique, abdominal, pelvien, "
    "thyroidienne, droit, droite, gauche, bilateral"
)

CONFIGS = {
    "V2_baseline": {},
    "V3_prompt": {"initial_prompt": PROMPT},
    "V4_prompt_hotwords": {
        "initial_prompt": PROMPT,
        "hotwords": HOTWORDS
    }
}

def normalize(text):
    text = unicodedata.normalize("NFKC", text.lower())
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())

with MANIFEST.open(encoding="utf-8-sig", newline="") as f:
    dataset = list(csv.DictReader(f))

print("Nombre d'audios :", len(dataset))

model = get_model()
summaries = []

for name, options in CONFIGS.items():
    print("\n==========", name, "==========")

    results = []

    for row in dataset:
        path = AUDIO / row["file"]
        reference = row["text_fr"]

        start = time.perf_counter()

        quality = decision(analyse_audio(path))
        prediction = ""
        status = "REJECT_ACOUSTIC"

        if quality != "REJECT":
            segments, _ = model.transcribe(
                str(path),
                language="fr",
                task="transcribe",
                beam_size=5,
                vad_filter=True,
                condition_on_previous_text=False,
                **options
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

        latency = time.perf_counter() - start

        ref = normalize(reference)
        hyp = normalize(prediction)

        result = {
            "audio_id": row["audio_id"],
            "reference": reference,
            "prediction": prediction,
            "status": status,
            "wer": round(wer(ref, hyp), 4),
            "cer": round(cer(ref, hyp), 4),
            "exact": int(ref == hyp),
            "latency_seconds": round(latency, 4)
        }

        results.append(result)

        print(
            row["audio_id"],
            "|", status,
            "| WER:", result["wer"],
            "|", prediction
        )

    refs = [normalize(r["reference"]) for r in results]
    hyps = [normalize(r["prediction"]) for r in results]

    n = len(results)

    summary = {
        "configuration": name,
        "audio_count": n,
        "wer_percent": round(wer(refs, hyps) * 100, 2),
        "cer_percent": round(cer(refs, hyps) * 100, 2),
        "exact_percent": round(
            100 * sum(r["exact"] for r in results) / n, 2
        ),
        "accepted": sum(
            r["status"] == "ACCEPT" for r in results
        ),
        "mean_latency_seconds": round(
            sum(r["latency_seconds"] for r in results) / n, 4
        )
    }

    summaries.append(summary)

    with (OUT / f"{name}.csv").open(
        "w", encoding="utf-8", newline=""
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(results[0].keys())
        )
        writer.writeheader()
        writer.writerows(results)

    print("\nRESULTAT :", json.dumps(summary, indent=2))

(OUT / "comparison.json").write_text(
    json.dumps(summaries, indent=2),
    encoding="utf-8"
)

print("\n========== COMPARAISON FINALE ==========")
print(json.dumps(summaries, indent=2))
