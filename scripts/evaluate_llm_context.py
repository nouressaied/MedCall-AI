import json
import time
import urllib.request
import subprocess
from pathlib import Path

from src.agent.agent_planner import CentralAgentPlanner
from src.audio.stt import transcrire_audio

OUT = Path("data/llm_benchmark")
OUT.mkdir(parents=True, exist_ok=True)

SCENARIOS = [
    {
        "message": "Je voudrais reserver une IRM du genou droit.",
        "route": "NEW_APPOINTMENT",
        "booking_state": "IDLE",
        "slots_available": 0
    },
    {
        "message": "Je prefere la semaine prochaine sauf lundi et samedi.",
        "route": "NEW_APPOINTMENT",
        "booking_state": "EXAM_CONFIRMED",
        "slots_available": 0
    },
    {
        "message": "Quels sont vos horaires d'ouverture ?",
        "route": "GENERAL_INFORMATION",
        "booking_state": "IDLE",
        "slots_available": 0
    }
]

print("Prechargement Whisper GPU...")

stt = transcrire_audio("data/audio/evaluation/H025.wav")
print("STT :", stt["transcription"])

results = []

for context in [4096, 2048, 1024]:

    print("\n========== CONTEXTE", context, "==========")

    metrics = {}

    def transport(payload):

        payload["options"]["num_ctx"] = context
        payload["keep_alive"] = "10m"

        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/chat",
            data=json.dumps(
                payload, ensure_ascii=False
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json"
            },
            method="POST"
        )

        start = time.perf_counter()

        with urllib.request.urlopen(
            req, timeout=180
        ) as response:
            raw = json.load(response)

        metrics.clear()
        metrics.update({
            "latency": round(
                time.perf_counter() - start, 4
            ),
            "load_seconds": round(
                raw.get("load_duration", 0) / 1e9, 4
            ),
            "prompt_tokens": raw.get(
                "prompt_eval_count", 0
            ),
            "generated_tokens": raw.get(
                "eval_count", 0
            ),
            "done_reason": raw.get(
                "done_reason", "UNKNOWN"
            )
        })

        return json.loads(raw["message"]["content"])

    agent = CentralAgentPlanner(
        model="llama3.1:8b",
        timeout=180,
        transport=transport
    )

    # Prechauffage apres changement de contexte
    agent.plan(
        "Je souhaite prendre un rendez-vous.",
        "NEW_APPOINTMENT",
        booking_state="IDLE"
    )

    for i, scenario in enumerate(SCENARIOS, 1):

        metrics.clear()

        start = time.perf_counter()

        plan = agent.plan(**scenario)

        elapsed = time.perf_counter() - start

        row = {
            "context": context,
            "scenario": i,
            "message": scenario["message"],
            "action": plan.action,
            "proposed_action": plan.proposed_action,
            "source": plan.source,
            "valid": plan.valid,
            "llm_calls": plan.llm_calls,
            "rejection_reason": plan.rejection_reason,
            "total_seconds": round(elapsed, 4),
            **metrics
        }

        results.append(row)

        print(json.dumps(
            row,
            indent=2,
            ensure_ascii=False
        ))

    subprocess.run(["ollama", "ps"])

    subprocess.run([
        "nvidia-smi",
        "--query-gpu=memory.used,memory.total",
        "--format=csv"
    ])

    (OUT / "context_comparison.json").write_text(
        json.dumps(
            results,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

print("\n========== BILAN FINAL ==========")

for ctx in [4096, 2048, 1024]:

    rows = [
        r for r in results
        if r["context"] == ctx
    ]

    valid = sum(r["valid"] for r in rows)

    mean = sum(
        r["total_seconds"] for r in rows
    ) / len(rows)

    print(
        "Contexte :", ctx,
        "| Valides :", valid, "/", len(rows),
        "| Latence moyenne :", round(mean, 3), "s"
    )

print("\nResultats sauvegardes dans :", OUT)
