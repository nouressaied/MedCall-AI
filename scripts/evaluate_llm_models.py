import json
import time
import subprocess
import urllib.request
from pathlib import Path

from src.agent.agent_planner import CentralAgentPlanner
from src.audio.stt import transcrire_audio

OUT = Path("data/llm_benchmark")
OUT.mkdir(parents=True, exist_ok=True)

SCENARIOS = [
    (
        "Je voudrais reserver une IRM du genou droit.",
        "NEW_APPOINTMENT",
        "IDLE",
        "IDENTIFY_EXAM"
    ),
    (
        "Je prefere la semaine prochaine sauf lundi et samedi.",
        "NEW_APPOINTMENT",
        "EXAM_CONFIRMED",
        "UPDATE_PREFERENCES"
    ),
    (
        "Quels sont vos horaires d'ouverture ?",
        "GENERAL_INFORMATION",
        "IDLE",
        "QUERY_RAG"
    )
]

print("Prechargement Whisper...")
transcrire_audio("data/audio/evaluation/H025.wav")

results = []

for variant in ["LLAMA_8B", "QWEN_3B"]:

    print("\n==========", variant, "==========")

    other_model = (
        "qwen2.5:3b"
        if variant == "LLAMA_8B"
        else "llama3.1:8b"
    )

    subprocess.run(["ollama", "stop", other_model],
                   capture_output=True)

    metrics = {}

    def transport(payload):

        payload["keep_alive"] = "10m"
        payload["options"]["num_ctx"] = 2048

        if variant in {"LLAMA_8B", "QWEN_3B"}:

            user_data = json.loads(
                payload["messages"][1]["content"]
            )

            allowed = user_data["allowed_actions"]

            payload["messages"][0]["content"] = (
                "Planificateur administratif MedCall-AI. "
                "Choisis une action autorisee selon le message "
                "et l'etat. IDENTIFY_EXAM si examen nomme. "
                "ASK_EXAM_DETAILS si examen insuffisamment precise. "
                "UPDATE_PREFERENCES si dates ou exclusions. "
                "ASK_SLOT_SELECTION si choix de creneau. "
                "QUERY_RAG pour horaires et informations. "
                "Aucun diagnostic, aucune reservation directe. "
                "N'invente ni examen, ni disponibilite, ni identite. "
                "Ne demande aucun secret ni donnee sensible. "
                "Extrais uniquement les faits explicites. "
                "JSON compact, objets vides si information absente, "
                "response null si non necessaire."
            )

            payload["format"] = {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": allowed
                    },
                    "entities": {
                        "type": "object"
                    },
                    "sentiment": {
                        "type": "object"
                    },
                    "exam": {
                        "type": "object"
                    },
                    "response": {
                        "type": ["string", "null"]
                    },
                    "constraints_hint": {
                        "type": "object"
                    }
                },
                "required": [
                    "action",
                    "entities",
                    "sentiment",
                    "exam",
                    "response",
                    "constraints_hint"
                ],
                "additionalProperties": False
            }

        request = urllib.request.Request(
            "http://127.0.0.1:11434/api/chat",
            data=json.dumps(
                payload, ensure_ascii=False
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json"
            }
        )

        start = time.perf_counter()

        with urllib.request.urlopen(
            request, timeout=180
        ) as response:
            raw = json.load(response)

        elapsed = time.perf_counter() - start

        metrics.clear()
        metrics.update({
            "latency": round(elapsed, 4),
            "prompt_tokens": raw.get("prompt_eval_count"),
            "generated_tokens": raw.get("eval_count"),
            "done_reason": raw.get("done_reason"),
            "load_seconds": round(
                raw.get("load_duration", 0) / 1e9, 4
            )
        })

        return json.loads(raw["message"]["content"])

    agent = CentralAgentPlanner(
        model="llama3.1:8b" if variant == "LLAMA_8B" else "qwen2.5:3b",
        transport=transport,
        timeout=180
    )

    agent.plan(
        "Je souhaite prendre un rendez-vous.",
        "NEW_APPOINTMENT",
        booking_state="IDLE"
    )

    for message, route, state, expected in SCENARIOS:

        metrics.clear()

        plan = agent.plan(
            message,
            route,
            booking_state=state
        )

        row = {
            "variant": variant,
            "message": message,
            "expected_action": expected,
            "proposed_action": plan.proposed_action,
            "final_action": plan.action,
            "direct_correct": (
                plan.proposed_action == expected
            ),
            "final_correct": plan.action == expected,
            "source": plan.source,
            "llm_calls": plan.llm_calls,
            **metrics
        }

        results.append(row)

        print(json.dumps(
            row, indent=2, ensure_ascii=False
        ))

    subprocess.run(["ollama", "ps"])

    subprocess.run([
        "nvidia-smi",
        "--query-gpu=memory.used,memory.total",
        "--format=csv"
    ])

    (OUT / "model_comparison.json").write_text(
        json.dumps(
            results, indent=2, ensure_ascii=False
        ),
        encoding="utf-8"
    )

print("\n========== BILAN FINAL ==========")

for variant in ["LLAMA_8B", "QWEN_3B"]:

    rows = [
        r for r in results
        if r["variant"] == variant
    ]

    measured = [
        r["latency"] for r in rows
        if "latency" in r
    ]

    correct = sum(
        r["direct_correct"] for r in rows
    )

    final = sum(
        r["final_correct"] for r in rows
    )

    print(
        variant,
        "| Propositions correctes :", correct, "/", len(rows),
        "| Actions finales correctes :", final, "/", len(rows),
        "| Latence moyenne :",
        round(sum(measured) / len(measured), 3)
        if measured else "N/A",
        "s"
    )

