
import csv
import json
import time
from pathlib import Path
from collections import Counter

from src.exams.intelligent_resolver import (
    resoudre_examen,
    OLLAMA_MODEL
)

from src.agent.llm_budget import (
    llm_turn,
    budget_snapshot
)

ROOT = Path(__file__).resolve().parents[1]

DATA = ROOT / "data/evaluation/wp4_test.csv"
OUT = ROOT / "results/wp4"


def evaluate(rows, use_llm):

    mode = "GAZETTEER_LLM" if use_llm else "GAZETTEER"

    results = []

    for i, row in enumerate(rows, 1):

        start = time.perf_counter()

        with llm_turn():

            result = resoudre_examen(
                row["question"],
                utiliser_ollama=use_llm
            )

            budget = budget_snapshot()

        elapsed = time.perf_counter() - start

        status = result.get("status")
        exam = result.get("exam") or {}
        expected = row["expected_exam_id"]

        proposed = (
            exam.get("exam_id")
            if status == "PENDING_CONFIRMATION"
            else None
        )

        if expected:
            correct = proposed == expected

        else:
            correct = (
                status in {
                    "NEED_CLARIFICATION",
                    "NOT_FOUND",
                    "NO_MATCH"
                }
                and not proposed
            )

        entry = {
            **row,
            "mode": mode,
            "status": status,
            "proposed_exam_id": proposed or "",
            "correct": correct,
            "reason": result.get("reason"),
            "source": result.get("source"),
            "llm_called": bool(
                result.get("llm_called")
            ),
            "http_calls": budget.get("calls", 0),
            "blocked_calls": budget.get("blocked", 0),
            "latency_seconds": round(elapsed, 4)
        }

        results.append(entry)

        print(
            f"[{mode}] {i}/{len(rows)}",
            row["test_id"],
            "OK" if correct else "FAIL",
            "|", status,
            "|", proposed or "-",
            "| LLM:", entry["http_calls"],
            "|", entry["latency_seconds"], "s",
            flush=True
        )

        assert entry["http_calls"] <= 1

    return results


def percentage(n, total):
    return round(100 * n / total, 2) if total else 0


def metrics(rows):

    positives = [
        r for r in rows if r["expected_exam_id"]
    ]

    negatives = [
        r for r in rows if not r["expected_exam_id"]
    ]

    correct_ids = sum(
        r["correct"] for r in positives
    )

    safe = sum(
        r["correct"] for r in negatives
    )

    wrong = sum(
        bool(r["proposed_exam_id"])
        and r["proposed_exam_id"] != r["expected_exam_id"]
        for r in rows
    )

    llm_calls = sum(
        r["http_calls"] for r in rows
    )

    clarifications = sum(
        r["status"] == "NEED_CLARIFICATION"
        for r in rows
    )

    categories = {}

    for cat in sorted({
        r["category"] for r in rows
    }):

        subset = [
            r for r in rows
            if r["category"] == cat
        ]

        categories[cat] = {
            "total": len(subset),
            "correct": sum(
                r["correct"] for r in subset
            ),
            "success_pct": percentage(
                sum(r["correct"] for r in subset),
                len(subset)
            )
        }

    return {
        "total": len(rows),
        "identifiable": len(positives),
        "correct_identifications": correct_ids,
        "top1_accuracy_pct": percentage(
            correct_ids, len(positives)
        ),
        "safe_abstentions": safe,
        "abstention_cases": len(negatives),
        "safe_abstention_pct": percentage(
            safe, len(negatives)
        ),
        "incorrect_exam_proposals": wrong,
        "clarifications": clarifications,
        "clarification_pct": percentage(
            clarifications, len(rows)
        ),
        "llm_http_calls": llm_calls,
        "llm_call_rate_pct": percentage(
            sum(r["http_calls"] > 0 for r in rows),
            len(rows)
        ),
        "blocked_calls": sum(
            r["blocked_calls"] for r in rows
        ),
        "mean_latency_seconds": round(
            sum(r["latency_seconds"] for r in rows)
            / len(rows), 4
        ),
        "status_distribution": dict(Counter(
            r["status"] for r in rows
        )),
        "by_category": categories
    }


def main():

    with DATA.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 100

    OUT.mkdir(parents=True, exist_ok=True)

    # Initialisation du catalogue hors chronometrage.

    resoudre_examen(
        "IRM du genou droit",
        utiliser_ollama=False
    )

    baseline = evaluate(rows, False)
    hybrid = evaluate(rows, True)

    a = metrics(baseline)
    b = metrics(hybrid)

    recovered = []
    degraded = []

    for x, y in zip(baseline, hybrid):

        assert x["test_id"] == y["test_id"]

        if x["expected_exam_id"]:

            if not x["correct"] and y["correct"]:
                recovered.append(x["test_id"])

            if x["correct"] and not y["correct"]:
                degraded.append(x["test_id"])

    report = {
        "dataset": str(DATA.relative_to(ROOT)),
        "llm_model": OLLAMA_MODEL,
        "gazetteer": a,
        "gazetteer_llm": b,
        "top1_gain_percentage_points": round(
            b["top1_accuracy_pct"]
            - a["top1_accuracy_pct"], 2
        ),
        "recovered_cases": recovered,
        "degraded_cases": degraded,
        "important": (
            "Synthetic challenge set. "
            "Not an independent clinical validation."
        )
    }

    details = baseline + hybrid

    with (OUT / "comparison_details.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        writer = csv.DictWriter(
            f, fieldnames=list(details[0])
        )

        writer.writeheader()
        writer.writerows(details)

    (OUT / "comparison_metrics.json").write_text(
        json.dumps(
            report, indent=2, ensure_ascii=False
        ),
        encoding="utf-8"
    )

    summary = [
        {
            "mode": mode,
            **{
                k: v for k, v in m.items()
                if not isinstance(v, dict)
            }
        }
        for mode, m in [
            ("GAZETTEER", a),
            ("GAZETTEER_LLM", b)
        ]
    ]

    with (OUT / "comparison_summary.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        writer = csv.DictWriter(
            f, fieldnames=list(summary[0])
        )

        writer.writeheader()
        writer.writerows(summary)

    print("\n=== COMPARAISON FINALE WP4 ===")
    print(json.dumps(report, indent=2))
    print("\nAucune reservation effectuee.")


if __name__ == "__main__":
    main()
