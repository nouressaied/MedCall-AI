import csv
import time
from pathlib import Path
from src.audio.stt import transcrire_audio

root = Path("data/preexam_calibration")
output = root / "evaluation_stt.csv"
rows = []

for path in sorted(root.rglob("*.wav")):
    print(f"\n[TEST] {path.name}")
    start = time.perf_counter()

    try:
        r = transcrire_audio(path)
        words = r.get("words", [])
        scores = [w["probability"] for w in words]

        neg_scores = [
            w["probability"] for w in words
            if w["word"].lower().strip(".,!? ") == "non"
        ]

        row = {
            "file": path.name,
            "category": path.parent.name,
            "transcription": r.get("transcription", ""),
            "status": r.get("status"),
            "mean_confidence": round(sum(scores)/len(scores), 4) if scores else None,
            "min_confidence": round(min(scores), 4) if scores else None,
            "non_confidence": round(min(neg_scores), 4) if neg_scores else None,
            "words": repr(words),
            "duration_ms": round((time.perf_counter()-start)*1000, 2)
        }

        rows.append(row)
        print(row)

    except Exception as e:
        print("[ERROR]", path.name, str(e))

if rows:
    with output.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

print(f"\n[FIN] {len(rows)} audios traites")
print(f"[RESULTATS] {output}")
