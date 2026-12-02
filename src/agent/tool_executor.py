"""Façade outil du calendrier : lecture vérifiée, aucune mutation de RDV."""
from __future__ import annotations

from src.agent.calendar_tools import chercher_creneaux


def search_available_slots(exam_id, preferences, *, limit=3):
    """Utilise seulement les préférences validées du parseur, jamais hints LLM."""
    return chercher_creneaux(
        exam_id, date=preferences.date, periode=preferences.periode,
        apres=preferences.apres, avant=preferences.avant,
        excluded_weekdays=preferences.excluded_weekdays,
        week_scope=preferences.week_scope, limite=limit,
    )


# Correspondance entre résultat validé du métier et action suivante observée.
_NEXT_BY_STATUS = {
    "EXAM_TO_CONFIRM": "ASK_EXAM_CONFIRMATION",
    "EXAM_CONFIRMATION_REQUIRED": "ASK_EXAM_CONFIRMATION",
    "DATE_PREFERENCE_REQUIRED": "ASK_DATE_PREFERENCE",
    "SLOTS_PROPOSED": "ASK_SLOT_SELECTION",
    "DAYS_PROPOSED": "ASK_DATE_PREFERENCE",
    "PATIENT_NAME_REQUIRED": "ASK_PATIENT_NAME",
    "AWAITING_CONFIRMATION": "REQUEST_FINAL_CONFIRMATION",
    "CONFIRMATION_REQUIRED": "REQUEST_FINAL_CONFIRMATION",
    "CONFIRMED": "REPORT_RESULT",
    "SIMULATED_CONFIRMATION": "REPORT_RESULT",
    "NO_SLOTS": "UPDATE_PREFERENCES",
    "NO_SLOTS_ON_DATE": "UPDATE_PREFERENCES",
}


def execute_booking_plan(plan, dialogue, texte, *, fallback=None):
    """Exécution pilotée par le plan, mais toujours via service métier sécurisé.

    Aucun SQL direct ici. `fallback` préserve le secours WP4 seulement
    si aucun LLM n'a été consommé par le planificateur.
    Renvoie (resultat, appels_wp4, trace) sans imprimer de données privées.
    """
    from src.agent.decision_validator import valider_execution_booking
    etat = dialogue.memoire.booking_state
    controle = valider_execution_booking(plan.as_dict(), etat)
    if not controle["authorized"]:
        return {"status": "AGENT_ACTION_REJECTED",
                "answer": "Je ne peux pas exécuter cette étape. Veuillez reformuler votre demande."}, 0, {
                "authorized": False, "reason": controle["reason"], "executed_tool": None}
    if plan.llm_calls == 0 and fallback is not None:
        result, wp4_calls = fallback(dialogue, texte)
    else:
        result, wp4_calls = dialogue.repondre(texte), 0
    trace = {"authorized": True, "reason": controle["reason"],
             "executed_tool": "PROTECTED_BOOKING_DIALOGUE",
             "requested_action": plan.action,
             "observed_next_action": _NEXT_BY_STATUS.get(result.get("status"), "NEED_CLARIFICATION"),
             "result_status": result.get("status"),
             "calendar_read_via_dialogue": result.get("status") in {
                 "SLOTS_PROPOSED", "NO_SLOTS", "NO_SLOTS_ON_DATE", "DAYS_PROPOSED"}}
    return result, wp4_calls, trace
