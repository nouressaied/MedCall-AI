"""Only numeric Ollama timings, never prompt/response text."""
import sys

def record(module, data):
    monitor = sys.modules.get("react_api.monitoring")
    if monitor is None or not isinstance(data, dict):
        return
    ctx = monitor.CURRENT.get()
    if ctx is None:
        return
    row = {"module": module}
    for k in ("total_duration", "load_duration", "prompt_eval_duration", "eval_duration", "prompt_eval_count", "eval_count"):
        v = data.get(k)
        if isinstance(v, (int,float)) and not isinstance(v,bool) and v >= 0:
            row[k.replace("_duration", "_ms")] = round(v / 1e6, 3) if k.endswith("_duration") else v
    if data.get("done_reason") in ("stop", "length"):
        row["done_reason"] = data["done_reason"]
    ctx.setdefault("ollama", []).append(row)
    for k in ("load_ms", "prompt_eval_ms", "eval_ms"):
        if k in row:
            ctx["stages"].append({"stage": "Ollama " + module + " " + k, "ms": row[k], "status":"OK"})
