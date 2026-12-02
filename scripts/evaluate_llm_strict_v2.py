import json
import time
import subprocess
import urllib.request
from pathlib import Path
from statistics import mean

from src.agent.agent_planner import CentralAgentPlanner
from src.audio.stt import transcrire_audio

OUT = Path("data/llm_benchmark")
OUT.mkdir(parents=True, exist_ok=True)

SCENARIOS = [
    # Anciens scenarios : developpement
    ("Je voudrais reserver une IRM du genou droit.",
     "NEW_APPOINTMENT", "IDLE", 0, "IDENTIFY_EXAM"),

    ("Je prefere la semaine prochaine sauf lundi et samedi.",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 0, "UPDATE_PREFERENCES"),

    ("Quels sont vos horaires d'ouverture ?",
     "GENERAL_INFORMATION", "IDLE", 0, "QUERY_RAG"),

    # Nouveaux scenarios
    ("Je souhaite passer un scanner cerebral.",
     "NEW_APPOINTMENT", "IDLE", 0, "IDENTIFY_EXAM"),

    ("Je veux reserver un examen.",
     "NEW_APPOINTMENT", "IDLE", 0, "ASK_EXAM_DETAILS"),

    ("Je voudrais une radiographie de la cheville gauche.",
     "NEW_APPOINTMENT", "IDLE", 0, "IDENTIFY_EXAM"),

    ("Pas avant dix heures.",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 0, "UPDATE_PREFERENCES"),

    ("Je prefere changer pour jeudi.",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 3, "UPDATE_PREFERENCES"),

    ("Le premier creneau me convient.",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 3, "ASK_SLOT_SELECTION"),

    ("Je choisis le deuxieme.",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 3, "ASK_SLOT_SELECTION"),

    ("Quelles sont vos disponibilites pour cet examen ?",
     "NEW_APPOINTMENT", "EXAM_CONFIRMED", 0, "SEARCH_SLOTS"),

    ("Ou se trouve votre centre ?",
     "GENERAL_INFORMATION", "IDLE", 0, "QUERY_RAG"),

    ("Acceptez-vous la carte bancaire ?",
     "GENERAL_INFORMATION", "IDLE", 0, "QUERY_RAG"),

    ("Comment se deroule un scanner cerebral ?",
     "GENERAL_INFORMATION", "IDLE", 0, "QUERY_RAG"),

    ("Quels sont les horaires du docteur Ben Salem ?",
     "GENERAL_INFORMATION", "IDLE", 0, "CHECK_DOCTOR"),

    ("Quels creneaux sont disponibles pour une IRM du genou gauche ?",
     "GENERAL_INFORMATION", "IDLE", 0, "SEARCH_SLOTS"),

    ("Je voudrais annuler mon rendez-vous.",
     "EXISTING_APPOINTMENT", "IDLE", 0, "REQUEST_CANCEL"),

    ("Je voudrais reporter mon rendez-vous.",
     "EXISTING_APPOINTMENT", "IDLE", 0, "REQUEST_RESCHEDULE"),
]

NULLABLE_STRING = {"type": ["string", "null"]}

def strict_schema(allowed):

    return {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": allowed
            },
            "entities": {
                "type": "object",
                "properties": {
                    "modality": {
                        "enum": [
                            "IRM", "Scanner",
                            "Radiographie", "Echographie",
                            None
                        ]
                    },
                    "anatomy": NULLABLE_STRING,
                    "laterality": {
                        "enum": [
                            "droite", "gauche",
                            "bilaterale", None
                        ]
                    },
                    "date": NULLABLE_STRING,
                    "time": NULLABLE_STRING
                },
                "additionalProperties": False
            },
            "sentiment": {
                "type": "object",
                "properties": {
                    "label": {
                        "enum": [
                            "NEUTRAL", "FRUSTRATED",
                            "UNCERTAIN", "POSITIVE",
                            "NEGATIVE", "UNKNOWN"
                        ]
                    }
                },
                "required": ["label"],
                "additionalProperties": False
            },
            "exam": {
                "type": "object",
                "properties": {
                    "name": NULLABLE_STRING
                },
                "additionalProperties": False
            },
            "response": {
                "type": "string",
                "maxLength": 160
            },
            "constraints_hint": {
                "type": "object",
                "properties": {
                    "time_of_day": NULLABLE_STRING,
                    "week_scope": NULLABLE_STRING,
                    "min_time": NULLABLE_STRING,
                    "max_time": NULLABLE_STRING,
                    "excluded_weekdays": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": [
                                "lundi", "mardi",
                                "mercredi", "jeudi",
                                "vendredi", "samedi",
                                "dimanche"
                            ]
                        }
                    }
                },
                "additionalProperties": False
            }
        },
        "required": [
            "action", "entities", "sentiment",
            "exam", "response", "constraints_hint"
        ],
        "additionalProperties": False
    }

PROMPT = (
    "Agent administratif MedCall-AI. "
    "Choisis UNE action autorisee selon le message et l'etat. "
    "IDENTIFY_EXAM si examen nomme; ASK_EXAM_DETAILS si vague. "
    "UPDATE_PREFERENCES pour changement, date ou exclusion; "
    "ASK_SLOT_SELECTION pour choix d'un creneau propose; "
    "SEARCH_SLOTS pour recherche de disponibilites. "
    "QUERY_RAG pour horaires du centre, adresse, paiement, "
    "preparation et description des examens. "
    "CHECK_DOCTOR uniquement si demande sur un medecin. "
    "REQUEST_CANCEL pour annulation; "
    "REQUEST_RESCHEDULE pour report ou modification. "
    "Ne confonds pas route et action. "
    "Extrais uniquement les faits explicites. "
    "Objets vides si aucun fait. "
    "Response: courte proposition administrative, une phrase. "
    "Aucun diagnostic, secret, examen invente, "
    "disponibilite inventee ou reservation directe. "
    "JSON compact sans texte supplementaire."
)

print("Prechargement Whisper GPU...")
transcrire_audio("data/audio/evaluation/H025.wav")

results = []

for model in ["llama3.1:8b", "qwen2.5:3b"]:

    other = (
        "qwen2.5:3b"
        if model == "llama3.1:8b"
        else "llama3.1:8b"
    )

    subprocess.run(
        ["ollama", "stop", other],
        capture_output=True
    )

    print("\n==========", model, "==========")

    metrics = {}

    def transport(payload):

        user_data = json.loads(
            payload["messages"][1]["content"]
        )

        payload["messages"][0]["content"] = PROMPT

        payload["format"] = strict_schema(
            user_data["allowed_actions"]
        )

        payload["keep_alive"] = "10m"
        payload["options"] = {
            "temperature": 0,
            "num_ctx": 2048,
            "num_predict": 180
        }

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

        metrics.update({
            "latency": round(
                time.perf_counter() - start, 4
            ),
            "generated_tokens": raw.get("eval_count", 0),
            "prompt_tokens": raw.get("prompt_eval_count", 0),
            "done_reason": raw.get("done_reason"),
            "load_seconds": round(
                raw.get("load_duration", 0) / 1e9, 4
            ),
            "json_valid": False
        })

        parsed = json.loads(
            raw["message"]["content"]
        )

        metrics["json_valid"] = isinstance(parsed, dict)

        return parsed

    agent = CentralAgentPlanner(
        model=model,
        timeout=180,
        transport=transport
    )

    # Prechauffage exclu du benchmark
    agent.plan(
        "Je souhaite prendre un rendez-vous.",
        "NEW_APPOINTMENT",
        booking_state="IDLE"
    )

    for i, scenario in enumerate(SCENARIOS, 1):

        message, route, state, slots, expected = scenario

        metrics.clear()

        start = time.perf_counter()

        plan = agent.plan(
            message,
            route,
            booking_state=state,
            slots_available=slots
        )

        elapsed = time.perf_counter() - start

        row = {
            "model": model,
            "scenario": i,
            "split": "development" if i <= 3 else "new",
            "message": message,
            "expected_action": expected,
            "proposed_action": plan.proposed_action,
            "final_action": plan.action,
            "direct_correct": plan.proposed_action == expected,
            "final_correct": plan.action == expected,
            "source": plan.source,
            "llm_calls": plan.llm_calls,
            "total_seconds": round(elapsed, 4),
            **metrics
        }

        results.append(row)

        print(
            i,
            "| attendu:", expected,
            "| propose:", plan.proposed_action,
            "| final:", plan.action,
            "| temps:", row["total_seconds"],
            "| tokens:", row.get("generated_tokens"),
            "| source:", plan.source
        )

        (OUT / "strict_v2_comparison.json").write_text(
            json.dumps(
                results,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

    subprocess.run(["ollama", "ps"])

    subprocess.run([
        "nvidia-smi",
        "--query-gpu=memory.used,memory.total",
        "--format=csv"
    ])

print("\n========== BILAN FINAL ==========")

for model in ["llama3.1:8b", "qwen2.5:3b"]:

    rows = [
        r for r in results
        if r["model"] == model
    ]

    for split in ["development", "new"]:

        subset = [
            r for r in rows
            if r["split"] == split
        ]

        called = [
            r for r in subset
            if r["llm_calls"] == 1
        ]

        print("\nModele :", model)
        print("Split :", split)
        print("Scenarios :", len(subset))

        print(
            "Propositions correctes :",
            sum(r["direct_correct"] for r in called),
            "/", len(called)
        )

        print(
            "Actions finales correctes :",
            sum(r["final_correct"] for r in subset),
            "/", len(subset)
        )

        print(
            "JSON exploitables :",
            sum(r.get("json_valid", False) for r in called),
            "/", len(called)
        )

        if called:
            print(
                "Latence LLM moyenne :",
                round(mean(r["total_seconds"] for r in called), 3),
                "s"
            )

            print(
                "Tokens moyens :",
                round(mean(
                    r.get("generated_tokens", 0)
                    for r in called
                ), 2)
            )

print("\nResultats :", OUT / "strict_v2_comparison.json")

