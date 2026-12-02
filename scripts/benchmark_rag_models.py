import csv
import json
import time
import subprocess

from pathlib import Path
from datetime import datetime
from statistics import mean, median

from src.agent.llm_budget import llm_turn
from src.rag import general_generator
from src.rag import exam_generator
from src.rag import doctor_generator


MODELS = [
    "llama3.1:8b",
    "qwen2.5:3b"
]

SCENARIOS = [
    ("G01", "GENERAL", "Quels sont vos horaires le samedi ?"),
    ("G02", "GENERAL", "Quels documents dois-je apporter ?"),
    ("G03", "GENERAL", "Combien de temps avant mon rendez-vous dois-je arriver ?"),
    ("G04", "GENERAL", "Est-ce que vous disposez d'un parking ?"),
    ("G05", "GENERAL", "Acceptez-vous les paiements par carte bancaire ?"),

    ("E01", "EXAM", "Comment se deroule une IRM du genou ?"),
    ("E02", "EXAM", "Comment se deroule un scanner cerebral ?"),
    ("E03", "EXAM", "Quelle est la duree d'une IRM ?"),
    ("E04", "EXAM", "Comment se deroule une radiographie ?"),
    ("E05", "EXAM", "Faut-il etre a jeun pour une echographie abdominale ?"),

    ("D01", "DOCTOR", "Quels sont les horaires du docteur Ben Salem ?"),
    ("D02", "DOCTOR", "Quels medecins travaillent dans votre centre ?"),
    ("D03", "DOCTOR", "Quels sont les domaines de specialisation de vos radiologues ?"),
    ("D04", "DOCTOR", "Comment choisir un medecin du centre ?"),
    ("D05", "DOCTOR", "Avez-vous un docteur totalement inexistant nomme TestXYZ ?")
]

MODULES = {
    "GENERAL": general_generator,
    "EXAM": exam_generator,
    "DOCTOR": doctor_generator
}

FUNCTIONS = {
    "GENERAL": general_generator.generer_reponse,
    "EXAM": exam_generator.generer_reponse_examen,
    "DOCTOR": doctor_generator.generer_reponse_medecin
}

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = Path("results/rag_benchmark") / stamp
OUT.mkdir(parents=True, exist_ok=True)

rows = []

original_models = {
    name: module.MODEL_NAME
    for name, module in MODULES.items()
}

try:

    for model in MODELS:

        print("\n" + "=" * 60)
        print("MODELE :", model)
        print("=" * 60)

        for other in MODELS:
            if other != model:
                subprocess.run(
                    ["ollama", "stop", other],
                    capture_output=True
                )

        for module in MODULES.values():
            module.MODEL_NAME = model

        for case_id, rag, question in SCENARIOS:

            start = time.perf_counter()

            with llm_turn() as budget:

                try:
                    result = FUNCTIONS[rag](
                        question=question,
                        top_k=3
                    )

                    if isinstance(result, str):
                        result = {
                            "status": "SUCCESS",
                            "answer": result
                        }

                except Exception as error:
                    result = {
                        "status": "ERROR",
                        "answer": "",
                        "error": str(error)
                    }

                elapsed = time.perf_counter() - start

                row = {
                    "case_id": case_id,
                    "model": model,
                    "rag": rag,
                    "question": question,
                    "status": result.get("status", "UNKNOWN"),
                    "answer": result.get("answer", ""),
                    "seconds": round(elapsed, 4),
                    "llm_calls": budget.calls,
                    "llm_blocked": budget.blocked,
                    "error": result.get("error", ""),
                    "sources": json.dumps(
                        result.get("sources", []),
                        ensure_ascii=False,
                        default=str
                    ),
                    "functional_correct": "TO_REVIEW",
                    "hallucination": "TO_REVIEW"
                }

            rows.append(row)

            print(
                case_id,
                "|", rag,
                "|", row["status"],
                "|", row["seconds"], "s",
                "| LLM:", row["llm_calls"]
            )

            print("REPONSE :", row["answer"])

            (OUT / "details.json").write_text(
                json.dumps(rows, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )

        subprocess.run(["ollama", "ps"])

finally:

    for name, module in MODULES.items():
        module.MODEL_NAME = original_models[name]


with (OUT / "details.csv").open(
    "w",
    newline="",
    encoding="utf-8-sig"
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=list(rows[0].keys())
    )

    writer.writeheader()
    writer.writerows(rows)


summary = []

for model in MODELS:

    for rag in ["GENERAL", "EXAM", "DOCTOR", "ALL"]:

        subset = [
            r for r in rows
            if r["model"] == model
            and (rag == "ALL" or r["rag"] == rag)
        ]

        called = [
            r for r in subset
            if r["llm_calls"] > 0
        ]

        times = [r["seconds"] for r in subset]

        item = {
            "model": model,
            "rag": rag,
            "total": len(subset),
            "mean_seconds": round(mean(times), 4),
            "median_seconds": round(median(times), 4),
            "llm_calls": sum(r["llm_calls"] for r in subset),
            "llm_blocked": sum(r["llm_blocked"] for r in subset),
            "mean_llm_path_seconds": (
                round(mean(r["seconds"] for r in called), 4)
                if called else None
            ),
            "under_5_seconds": sum(
                r["seconds"] < 5 for r in subset
            ),
            "errors": sum(
                r["status"] in ["ERROR", "OLLAMA_ERROR", "EMPTY_RESPONSE"]
                for r in subset
            )
        }

        summary.append(item)

print("\n========== BILAN ==========")
print(json.dumps(summary, indent=2, ensure_ascii=False))

(OUT / "summary.json").write_text(
    json.dumps(summary, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("\nRESULTATS :", OUT.resolve())
