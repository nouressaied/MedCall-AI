import atexit
import io
import os

import csv
import json
import math
import sqlite3
import statistics
import subprocess
import sys
import time

from pathlib import Path
from unittest.mock import patch
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/audio/evaluation"

IDS = (
    [f"H{i:03}" for i in range(15, 25)]
    + ["H026", "H029"]
    + [f"H{i:03}" for i in range(30, 38)]
)


def generate_audio(text_file, output_file):

    import soundfile as sf
    import numpy as np

    from src.audio.tts import initialiser_tts

    text = Path(text_file).read_text(encoding="utf-8")

    start = time.perf_counter()

    engine = initialiser_tts()
    engine.save_to_file(text, str(output_file))
    engine.runAndWait()

    for _ in range(50):

        try:
            audio, sr = sf.read(output_file)

            if (
                len(audio)
                and np.isfinite(audio).all()
                and np.max(np.abs(audio)) > 1e-5
            ):
                break

        except (OSError, RuntimeError):
            pass

        time.sleep(0.1)

    else:
        raise RuntimeError("Audio TTS invalide")

    result = {
        "tts_seconds": time.perf_counter() - start,
        "response_duration_seconds": len(audio) / sr,
        "sample_rate": sr
    }

    print("TTS_RESULT=" + json.dumps(result))


def main():

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    out = ROOT / "results/e2e_piper_final" / stamp
    out.mkdir(parents=True, exist_ok=False)

    with (DATA / "audio_manifest.csv").open(
        encoding="utf-8-sig",
        newline=""
    ) as f:

        manifest = {
            r["audio_id"]: r
            for r in csv.DictReader(f)
        }

    assert len(IDS) == 20

    original_connect = sqlite3.connect

    def readonly_connect(*args, **kwargs):

        conn = original_connect(*args, **kwargs)

        conn.execute("PRAGMA query_only=ON")

        return conn

    details = []

    with patch.object(sqlite3, "connect", readonly_connect):

        import app

        from src.audio.stt import (
            transcrire_audio,
            get_model
        )

        # Initialisation hors benchmark.
        # Le calendrier principal n'est pas initialise ici.

        start = time.perf_counter()

        get_model()

        stt_load = time.perf_counter() - start

        print("Whisper charge :", round(stt_load, 3), "s")

        # Prechauffage des composants locaux.
        start = time.perf_counter()

        app._predict_wp5_for_wp7("Bonjour, merci.")

        wp5_load = time.perf_counter() - start

        print("WP5 charge :", round(wp5_load, 3), "s")


        from react_api.voice_backend import VoiceBackend
        from src.audio.tts import preparer_texte_vocal
        import soundfile as sf
        import numpy as np

        piper = VoiceBackend()
        atexit.register(piper.close)

        start = time.perf_counter()
        piper.synthesize(preparer_texte_vocal("Bonjour."))
        piper_warmup = time.perf_counter() - start

        print("Piper warmup:", round(piper_warmup, 3), "s")

        for i, aid in enumerate(IDS, 1):


            row = manifest[aid]

            print("\n" + "=" * 60)
            print(f"AUDIO {i}/{len(IDS)} : {aid}")

            session = app.nouvelle_session()

            record = {
                "audio_id": aid,
                "category": row["category"],
                "reference": row["text_fr"],
                "transcription": "",
                "stt_status": "",
                "response": "",
                "stt_seconds": None,
                "agent_seconds": None,
                "tts_seconds": None,
                "tts_wall_seconds": None,
                "total_processing_seconds": None,
                "total_wall_seconds": None,
                "response_duration_seconds": None,
                "llm_calls": None,
                "llm_blocked": None,
                "wp7_phase": None,
                "wp7_status": None,
                "technical_success": False,
                "tts_engine": "",
                "sample_rate": None,
                "functional_success": "",
                "clarification": "",
                "escalation": "",
                "review_comment": "",
                "error": ""
            }

            total_start = time.perf_counter()

            try:

                start = time.perf_counter()

                stt = transcrire_audio(
                    DATA / row["file"]
                )

                record["stt_seconds"] = (
                    time.perf_counter() - start
                )

                text = stt["transcription"]

                record["transcription"] = text
                record["stt_status"] = stt["status"]

                start = time.perf_counter()

                if text.strip():
                    # MEDCALL_WP2_BENCHMARK_TEMPORAL_V1
                    response = app.traiter_resultat_stt(
                        stt, session
                    )

                else:
                    response = app._wp7.audio_failure(
                        session
                    )

                record["agent_seconds"] = (
                    time.perf_counter() - start
                )

                assert isinstance(response, str)
                assert response.strip()

                record["response"] = response

                budget = session.get("_llm_budget")

                if not text.strip():
                    budget = {"calls": 0, "blocked": 0}

                if not isinstance(budget, dict):
                    raise RuntimeError(
                        "Budget LLM absent"
                    )

                record["llm_calls"] = budget["calls"]

                record["llm_blocked"] = budget["blocked"]

                assert 0 <= budget["calls"] <= 1

                record["wp7_phase"] = (
                    app._wp7.state(session).get("phase")
                )

                record["wp7_status"] = (
                    session.get("_wp7_status")
                )

                text_path = out / f"{aid}_response.txt"

                wav_path = out / f"{aid}_response.wav"

                text_path.write_text(
                    response,
                    encoding="utf-8"
                )

                start = time.perf_counter()


                raw = piper.synthesize(
                    preparer_texte_vocal(response)
                )

                record["tts_seconds"] = (
                    time.perf_counter() - start
                )

                wav_path.write_bytes(raw)
                audio, sr = sf.read(io.BytesIO(raw))

                assert len(audio) > 0
                assert np.isfinite(audio).all()
                assert np.max(np.abs(audio)) > 1e-5

                record["tts_wall_seconds"] = (
                    time.perf_counter() - start
                )

                record["response_duration_seconds"] = (
                    len(audio) / sr
                )

                record["sample_rate"] = sr
                record["tts_engine"] = "piper"


                record["total_processing_seconds"] = (
                    record["stt_seconds"]
                    + record["agent_seconds"]
                    + record["tts_seconds"]
                )

                record["technical_success"] = True

            except Exception as exc:

                record["error"] = (
                    type(exc).__name__
                    + ": "
                    + str(exc)
                )

                print("ERROR:", record["error"])

            record["total_wall_seconds"] = (
                time.perf_counter() - total_start
            )

            details.append(record)

            print("Transcription:", record["transcription"])
            print("Reponse:", record["response"])
            print("LLM calls:", record["llm_calls"])
            print("WP7 phase:", record["wp7_phase"])
            print("Latence:", record["total_processing_seconds"])
            print("Technical success:", record["technical_success"])

            # Sauvegarde progressive.
            with (out / "e2e_details.csv").open(
                "w",
                encoding="utf-8-sig",
                newline=""
            ) as f:

                writer = csv.DictWriter(
                    f,
                    fieldnames=list(details[0])
                )

                writer.writeheader()
                writer.writerows(details)

    successful = [
        r for r in details
        if r["technical_success"]
    ]

    latencies = sorted(
        r["total_processing_seconds"]
        for r in successful
    )

    summary = {
        "total": len(details),
        "technical_success": len(successful),
        "technical_failures": (
            len(details) - len(successful)
        ),
        "stt_accepted": sum(
            r["stt_status"] == "ACCEPT"
            for r in details
        ),
        "llm_calls": sum(
            r["llm_calls"] or 0
            for r in details
        ),
        "llm_blocked": sum(
            r["llm_blocked"] or 0
            for r in details
        ),
        "budget_violations": sum(
            (r["llm_calls"] or 0) > 1
            for r in details
        ),
        "transferred": sum(
            r["wp7_phase"] == "TRANSFERRED"
            for r in details
        ),
        "transfer_offered": sum(
            r["wp7_phase"] == "OFFERED"
            for r in details
        ),
        "stt_load_seconds": stt_load,
        "wp5_load_seconds": wp5_load,
        "mean_processing_seconds": (
            statistics.mean(latencies)
            if latencies else None
        ),
        "median_processing_seconds": (
            statistics.median(latencies)
            if latencies else None
        ),
        "p95_processing_seconds": (
            latencies[math.ceil(.95 * len(latencies)) - 1]
            if latencies else None
        ),
        "under_5_seconds": sum(
            x < 5 for x in latencies
        ),
        "mean_wall_seconds": (
            statistics.mean(
                r["total_wall_seconds"]
                for r in successful
            )
            if successful else None
        ),
        "functional_evaluation": "MANUAL_REVIEW_REQUIRED",
        "database_mode": "QUERY_ONLY",
        "limitations": [
            "Single recorded speaker.",
            "Single-turn audio evaluation.",
            "No live booking or cancellation.",
            "TTS subprocess overhead excluded from processing latency.",
            "Some models can still have cold-start latency.",
            "Technical success is not functional correctness."
        ]
    }


    summary["tts_engine"] = "Piper fr_FR-siwis-medium"
    summary["tts_mode"] = "persistent"
    summary["piper_warmup_seconds"] = piper_warmup

    summary["configuration"] = {
        key: os.getenv(key)
        for key in (
            "MEDCALL_TTS_ENGINE",
            "MEDCALL_BOOKING_FAST_PATH",
            "MEDCALL_CONVERSATION_V4",
            "MEDCALL_WP2_WP3_CANDIDATE"
        )
    }

    summary["component_mean_seconds"] = {
        key: statistics.mean(
            r[key] for r in successful
        ) if successful else None
        for key in (
            "stt_seconds",
            "agent_seconds",
            "tts_seconds",
            "tts_wall_seconds"
        )
    }

    wall = sorted(
        r["total_wall_seconds"] for r in successful
    )

    summary["wall_under_5_seconds"] = sum(
        x < 5 for x in wall
    )

    summary["wall_p95_seconds"] = (
        wall[math.ceil(.95 * len(wall)) - 1]
        if wall else None
    )

    summary["limitations"] = [
        "Single recorded speaker.",
        "Reused single-turn audio corpus.",
        "SQLite query-only benchmark.",
        "No live booking or cancellation.",
        "Model warmup excluded from per-turn latency.",
        "No HTTP or browser playback latency.",
        "Technical success is not functional correctness."
    ]

    piper.close()
    atexit.unregister(piper.close)

    (out / "e2e_summary.json").write_text(

        json.dumps(
            summary,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n=== E2E SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print("\nRESULTS:", out)


if __name__ == "__main__":

    if len(sys.argv) == 4 and sys.argv[1] == "--tts":

        generate_audio(
            Path(sys.argv[2]),
            Path(sys.argv[3])
        )

    else:
        main()
