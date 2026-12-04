
"""Budget global des appels LLM par tour."""

from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass
class TurnBudget:
    limit: int = 1
    calls: int = 0
    blocked: int = 0
    modules: list = field(default_factory=list)


_current_budget = ContextVar(
    "medcall_llm_budget",
    default=None
)


@contextmanager
def llm_turn():

    existing = _current_budget.get()

    if existing is not None:
        yield existing
        return

    budget = TurnBudget()
    token = _current_budget.set(budget)

    try:
        yield budget
    finally:
        _current_budget.reset(token)


def authorize_llm_call(module):

    budget = _current_budget.get()

    if budget is None:
        return True

    if budget.calls >= budget.limit:
        budget.blocked += 1
        return False

    budget.calls += 1
    budget.modules.append(module)

    return True


def budget_snapshot():

    budget = _current_budget.get()

    if budget is None:
        return None

    return {
        "limit": budget.limit,
        "calls": budget.calls,
        "blocked": budget.blocked,
        "modules": list(budget.modules)
    }


# MEDCALL_GLOBAL_HTTP_GUARD_V1

import urllib.request
import urllib.error


class LLMBudgetExceeded(urllib.error.URLError):
    pass


def guarded_urlopen(module, *args, **kwargs):

    if not authorize_llm_call(module):
        raise LLMBudgetExceeded(
            "Global LLM budget exhausted"
        )

    if args and isinstance(args[0], urllib.request.Request):
        import json, os
        request = args[0]
        if request.full_url in ("http://127.0.0.1:11434/api/chat", "http://127.0.0.1:11434/api/generate") and request.data:
            try:
                payload = json.loads(request.data)
                if payload.get("model") == "qwen2.5:3b" and os.getenv("MEDCALL_QWEN_KEEPALIVE", "1") == "1":
                    payload["keep_alive"] = "30m"
                    # Same context size across Qwen requests; opt-in only.
                    if os.getenv("MEDCALL_QWEN_CTX4096", "0") == "1":
                        payload.setdefault("options", {})["num_ctx"] = 4096
                    request.data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    request.remove_header("Content-length")
            except (ValueError, TypeError, AttributeError):
                pass
    return urllib.request.urlopen(*args, **kwargs)
