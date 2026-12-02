import csv
import time
from pathlib import Path

from src.audio.stt import get_model, gate
from src.audio.audio_quality import analyse_audio, decision

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "data/audio/recordings"
OUT = ROOT / "data/audio_benchmark/medical_context"
OUT.mkdir(parents=True, exist_ok=True)

FILES = [
    "patient_20261130_220521_323754.wav",
    "patient_20261130_220627_789388.wav",
    "patient_20261130_220655_855557.wav",
    "patient_20261130_220719_972761.wav",
    "patient_20261130_220801_144114.wav",
    "patient_20261128_125521_243179.wav",
]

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
    "V2": {},
    "V4": {
        "initial_prompt": PROMPT,
        "hotwords": HOTWORDS
    }
}

model = get_model()
results = []

for filename in FILES:
    path = AUDIO / filename

    if not path.is_file():
        raise FileNotFoundError(path)

    print("\n==========", filename, "==========")

    quality = decision(analyse_audio(path))

    for name, options in CONFIGS.items():
        start = time.perf_counter()
        raw = ""
        prediction = ""
        lp = None
        ns = None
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

        elapsed = time.perf_counter() - start

        results.append({
            "file": filename,
            "configuration": name,
            "prediction": prediction,
            "raw_prediction": raw,
            "status": status,
            "avg_logprob": lp,
            "no_speech_prob": ns,
            "latency_seconds": round(elapsed, 4)
        })

        print(name, ":", prediction)
        print("Status :", status)
        print("Logprob :", lp)
        print("Latence :", round(elapsed, 3), "s")

output = OUT / "difficult_audio_comparison.csv"

with output.open("w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(
        f, fieldnames=list(results[0].keys())
    )
    writer.writeheader()
    writer.writerows(results)

print("\n========== FIN DU TEST ==========")
print("Transcriptions :", len(results))
print("Resultats :", output)
