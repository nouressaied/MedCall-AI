"""WP6 — contrat unifié issu des résultats validés par les outils métiers.
Aucune donnée nominative patient n'est publiée dans les journaux.
"""

def build_booking_contract(plan, dialogue, result, trace, total_llm_calls):
    memory=dialogue.memoire
    state=getattr(memory, "booking_state", "IDLE")
    keys=("modality", "anatomy", "laterality", "date", "time")
    entities={k:getattr(memory,k,None) for k in keys}
    confirmed=bool(getattr(memory,"exam_id",None)) and state in {
        "EXAM_CONFIRMED", "SLOT_SELECTED", "AWAITING_CONFIRMATION", "CONFIRMED"}
    proposal=getattr(plan,"model_json",{}) or {}
    sent=proposal.get("sentiment") if isinstance(proposal.get("sentiment"),dict) else {}
    label=sent.get("label") if isinstance(sent.get("label"),str) else "UNKNOWN"
    if label.upper() not in {"NEUTRAL", "FRUSTRATED", "UNCERTAIN", "POSITIVE", "NEGATIVE"}:
        label="UNKNOWN"
    label=label.upper()
    collected=[k for k,v in entities.items() if v is not None]
    if getattr(memory,"patient_name",None):collected.append("patient_name")
    return {
        "route": "NEW_APPOINTMENT",
        "action": plan.action,
        "entities": entities,
        "sentiment": {"label":label,"source":"LLM_UNVALIDATED" if label!="UNKNOWN" else "WP5_PENDING"},
        "exam": {"exam_id":getattr(memory,"exam_id",None),
                 "resolved_via_wp4":bool(getattr(memory,"exam_id",None)),
                 "confirmed_by_patient":confirmed},
        "information_collected":collected,
        "confirmation": {"required":True,"state":state,
                         "booking_confirmed":result.get("status")=="CONFIRMED"},
        "tool":trace.get("executed_tool"),
        "observed_next_action":trace.get("observed_next_action"),
        "status":result.get("status"),
        "response":result.get("answer"),
        "response_source":"VALIDATED_BUSINESS_TOOL",
        "llm_calls":total_llm_calls,
        "can_write_sqlite_directly":False,
    }

def validate_contract(c):
    required={"route","action","entities","sentiment","exam","information_collected","confirmation","response","llm_calls"}
    if not isinstance(c,dict) or not required.issubset(c):raise ValueError("Contrat WP6 incomplet")
    if not isinstance(c["entities"],dict) or not isinstance(c["sentiment"],dict):raise ValueError("JSON invalide")
    if type(c["llm_calls"]) is not int or not 0<=c["llm_calls"]<=1:raise ValueError("Budget LLM depasse")
    if c["exam"].get("confirmed_by_patient") and not c["exam"].get("resolved_via_wp4"):raise ValueError("Examen non revalide")
    if c["confirmation"].get("booking_confirmed") and c["confirmation"].get("state")!="CONFIRMED":raise ValueError("Confirmation incoherente")
    if c.get("can_write_sqlite_directly") is not False:raise ValueError("Mutation directe interdite")
    return True

def safe_log_contract(c):
    public=dict(c)
    public["response"]="<réponse présente ; masquée>" if c["response"] else None
    return public
