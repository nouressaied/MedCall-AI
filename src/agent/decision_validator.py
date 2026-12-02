"""Garde-fous supplémentaires avant exposition d'un plan agentique."""
from __future__ import annotations

MUTATIONS = frozenset({"CREATE_APPOINTMENT", "CANCEL_APPOINTMENT", "RESCHEDULE_APPOINTMENT"})


def valider_plan_lecture(plan: dict) -> dict:
    """Aucun plan LLM n'a de privilège d'écriture sur le calendrier."""
    p = dict(plan)
    if p.get("action") in MUTATIONS or p.get("can_write_sqlite") is not False:
        return {"authorized": False, "reason": "MUTATION_FORBIDDEN"}
    return {"authorized": True, "action": p.get("action"), "reason": "READ_OR_DIALOGUE_ONLY"}


def valider_execution_booking(plan: dict, etat_reel: str) -> dict:
    """Refuse toute mutation directe et toute action étrangère au parcours."""
    from src.agent.agent_planner import _allowed
    controle = valider_plan_lecture(plan)
    if not controle["authorized"]:
        return controle
    if plan.get("route") != "NEW_APPOINTMENT":
        return {"authorized": False, "reason": "WRONG_ROUTE"}
    if plan.get("action") not in _allowed("NEW_APPOINTMENT", etat_reel):
        return {"authorized": False, "reason": "INVALID_STATE_TRANSITION"}
    return {"authorized": True, "reason": "BOOKING_TOOL_ALLOWED", "action": plan["action"]}
