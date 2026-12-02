"""WP7: simulated handoff, pre-action policy and metadata-only audit."""
import json
import re
import unicodedata
import uuid
import time
from datetime import datetime, timezone
from pathlib import Path

LIMIT = 2
CLARIFICATION_FAILURE_LIMIT = 2
AUDIT = Path(__file__).resolve().parents[2] / "data" / "logs" / "wp7_events.jsonl"
AMBIGUOUS = {"EXAM_REQUIRED","NEED_CLARIFICATION","AMBIGUOUS_EXAM","MISSING_MODALITY","MISSING_ANATOMY","NOT_FOUND","UNKNOWN_INFORMATION","INTENT_UNCERTAIN"}
ROUTES = {"NEW_APPOINTMENT","EXISTING_APPOINTMENT","GENERAL_INFORMATION","HUMAN_TRANSFER"}
YES = {"oui","oui merci","oui je confirme","je confirme","d accord","bien sur","volontiers"}
NO = {"non","non merci","continuer","je prefere continuer","pas maintenant"}
def norm(text):
    t = unicodedata.normalize("NFKD", str(text).casefold())
    return " ".join(re.sub(r"[^a-z0-9 ]"," ", "".join(c for c in t if not unicodedata.combining(c))).split())


# MEDCALL_WP7_DIALOGUE_V2

YES.update({
    "oui oui",
    "exactement",
    "tout a fait",
    "oui s il vous plait",
    "oui je suis d accord",
    "oui je veux bien",
    "oui je prefere parler au secretariat",
    "oui vous pouvez me transferer",
    "avec plaisir",
})

NO.update({
    "non non",
    "non je prefere continuer",
    "non je prefere continuer avec vous",
    "je prefere continuer avec vous",
    "non je veux continuer avec vous",
    "non je souhaite continuer",
    "non pas maintenant",
    "non ce n est pas necessaire",
    "non je n en ai pas besoin",
    "non merci je prefere continuer",
    "non je ne veux pas etre transfere",
    "non je ne veux pas etre transferee",
})



# MEDCALL_COMMON_CONFIRMATION_V1
def transfer_decision(t):
    from src.agent.confirmation import decision_confirmation
    return decision_confirmation(t, "transfer")


def explicit(t):
    if re.search(r"\b(?:ne veux pas|ne souhaite pas|pas besoin de|pas envie de)\b",t):
        return False
    return bool(re.search(r"\b(?:passez moi|transferez moi|mettez moi en relation avec|parler (?:a|avec)|etre transfere(?:e)? (?:a|vers)|joindre|je veux|je voudrais|je souhaite) (?:a |avec )?(?:un |une |le |la |du |au )?(?:agent humain|humain|personne|secretaire|secretariat|operateur|conseiller)\b",t) or t in {"un humain","une personne","le secretariat","une secretaire","agent humain"})

def state(session):
    return session.setdefault("_wp7", {"id":uuid.uuid4().hex,"phase":"ACTIVE","audio_failures":0,"ambiguities":0,"clarification_pending":False})

def log(session, event, reason, started, score=None):
    st=state(session)
    session["_wp7_last_event"] = {"event": event, "reason": reason}
    route=session.get("_wp7_route")
    status=session.get("_wp7_status")
    exam=session.get("_wp7_exam")
    confidence=session.get("_wp7_confidence")
    record={"session_id":st["id"],"timestamp":datetime.now(timezone.utc).isoformat(),
            "event":event,"reason":reason,"route":route if route in ROUTES else None,
            "status":status if status in AMBIGUOUS or status in {"EXAM_TO_CONFIRM","SLOTS_PROPOSED","CONFIRMED","DATE_PREFERENCE_REQUIRED","AWAITING_CONFIRMATION"} else None,
            "exam_id":exam if isinstance(exam,str) and re.fullmatch(r"EX[0-9]{3,6}",exam) else None,
            "intent_confidence":round(float(confidence),4) if isinstance(confidence,(int,float)) and 0<=confidence<=1 else None,
            "frustration_score":round(float(score),4) if isinstance(score,(int,float)) else None,
            "duration_ms":round((time.monotonic()-started)*1000)}
    try:
        AUDIT.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT.open("a",encoding="utf-8") as f:
            f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n")
    except (OSError, ValueError):
        print("[WP7] AUDIT_WRITE_FAILED")

def clear_pending(session):
    # MEDCALL_WP2_CLEAR_TEMPORAL_PENDING
    session.pop("_wp2_temporal_pending", None)
    # The wrapper blocks further actions even if booking memory remains.
    session["cancellation"]=None
    session["pending_doctor_question"]=None
    session["booking_clarification_pending"]=False

def transfer(session,reason,started,score=None):
    state(session)["phase"]="TRANSFERRED"
    clear_pending(session)
    log(session,"TRANSFER_SIMULATED",reason,started,score)
    print("[WP7] TRANSFER_SIMULATED |",reason)
    if reason=="POTENTIAL_EMERGENCY":
        return "Vos symptômes peuvent nécessiter une prise en charge urgente. Contactez immédiatement les services d'urgence médicale. Aucun secours n'est contacté automatiquement."
    if reason=="MEDICAL_OUT_OF_SCOPE":
        return "Je ne peux pas fournir de diagnostic ni de conseil médical personnalisé. Je vous invite à consulter un professionnel de santé."
    return "Votre demande nécessite une assistance humaine. Transfert vers le secrétariat simulé : aucun appel réel n'est effectué."

def audio_failure(session):
    start=time.monotonic()
    st=state(session)
    for key in ("_wp7_status","_wp7_route","_wp7_exam","_wp7_confidence"):
        session[key]=None
    if st["phase"]=="TRANSFERRED":
        return "Le transfert est déjà simulé. Commencez une nouvelle conversation pour reprendre."
    st["audio_failures"]+=1
    if st["audio_failures"]>=LIMIT:
        st["phase"] = "OFFERED"
        st["audio_failures"] = 0
        session.pop("_wp2_temporal_pending", None)
        log(session, "OFFER", "AUDIO_FAILURE_LIMIT", start)
        return (
            "J'ai du mal \u00e0 vous entendre. "
            "Souhaitez-vous parler au secr\u00e9tariat "
            "ou r\u00e9essayer avec moi ?"
        )
    log(session,"REPEAT","AUDIO_FAILURE",start)
    return "Je ne vous ai pas bien entendu. Pouvez-vous répéter ?"

def clinical_request(t):
    return bool(re.search(r"\b(?:est ce (?:que )?(?:c est |mes symptomes sont )?grave|quel diagnostic|quel traitement|dois je prendre (?:un |des )?medicament|est ce une urgence|interpretez mes resultats|que signifient mes resultats|quel examen dois je faire|est ce dangereux pour moi)\b", t))

def original_safety(text, security):
    """Vérifie les mêmes signaux avant de substituer une correction STT."""
    safety = security(text)
    if safety.get("status") == "ESCALATE":
        return safety
    normalized = norm(text)
    if explicit(normalized):
        return {"status": "ESCALATE", "reason": "HUMAN_REQUEST"}
    if clinical_request(normalized):
        return {"status": "ESCALATE", "reason": "MEDICAL_OUT_OF_SCOPE"}
    return safety



# MEDCALL_CONTEXTUAL_FRUSTRATION_V1

def is_business_confirmation(text, session):
    from src.agent.confirmation import decision_confirmation

    cancellation = session.get("cancellation")

    if (
        isinstance(cancellation, dict)
        and cancellation.get("step") == "CONFIRM"
    ):
        return decision_confirmation(
            text, "cancellation"
        ) in {"YES", "NO"}

    booking = session.get("booking")
    memory = getattr(booking, "memoire", None)
    booking_state = getattr(memory, "booking_state", None)

    contexts = {
        "AWAITING_CONFIRMATION": "booking",
        "EXAM_TO_CONFIRM": "exam",
        "EXAM_CONFIRMED": "exam",
    }

    context = contexts.get(booking_state)

    if context:
        return decision_confirmation(
            text, context
        ) in {"YES", "NO"}

    return False


def turn(text,session,core,predict,security):
    start=time.monotonic()
    st=state(session)
    session["_wp7_status"]=None
    session["_wp7_route"]=None
    session["_wp7_exam"]=None
    session["_wp7_confidence"]=None
    t=norm(text)
    if not t:
        return audio_failure(session)
    st["audio_failures"]=0
    # Security before any business operation, including confirmation and cancellation.
    try:
        safety=security(text)
        session["_wp7_safety"] = {"status": safety.get("status"), "reason": safety.get("reason")}
    except Exception:
        return transfer(session,"SECURITY_FILTER_FAILURE",start)
    if safety.get("status")=="ESCALATE" and safety.get("reason")=="POTENTIAL_EMERGENCY":
        return transfer(session,"POTENTIAL_EMERGENCY",start)
    if st["phase"]=="TRANSFERRED":
        return "Le transfert est déjà simulé. Commencez une nouvelle conversation pour reprendre."
    if safety.get("status")=="ESCALATE":
        reason = "HUMAN_REQUEST" if safety.get("category") == "HUMAN_REQUEST" or safety.get("reason") == "HUMAN_REQUEST" else "MEDICAL_OUT_OF_SCOPE"
        return transfer(session,reason,start)
    if explicit(t):
        session["_wp7_safety"] = {"status": "ESCALATE", "reason": "HUMAN_REQUEST"}
        return transfer(session,"HUMAN_REQUEST",start)
    # Conservative supplement for clinical questions, never a clinical assessment.
    if clinical_request(t):
        session["_wp7_safety"] = {"status": "ESCALATE", "reason": "MEDICAL_OUT_OF_SCOPE"}
        return transfer(session,"MEDICAL_OUT_OF_SCOPE",start)
    if st["phase"]=="OFFERED":
        if transfer_decision(t) == "YES":
            return transfer(session,"FRUSTRATION_ACCEPTED",start)
        if transfer_decision(t) == "NO":
            st["phase"]="ACTIVE"
            log(session,"RESUME","TRANSFER_DECLINED",start)
            return "Bien sûr, poursuivons. Comment puis-je vous aider ?"
        log(session,"CLARIFY","TRANSFER_DECISION_PENDING",start)
        return "Souhaitez-vous parler au secrétariat ou continuer avec moi ?"

    # MEDCALL_DOCTOR_ABANDON_FIX_V1
    if (
        st["phase"] == "ACTIVE"
        and session.get("pending_doctor_question")
        and t in {
            "annuler", "abandonner", "stop",
            "laisser tomber", "j abandonne"
        }
    ):
        session["pending_doctor_question"] = None
        session.pop("last_doctor_query", None)

        st["ambiguities"] = 0
        st["clarification_pending"] = False

        log(
            session,
            "CONTINUE",
            "DOCTOR_SEARCH_ABANDONED",
            start
        )

        return "Très bien, j'arrête cette recherche de disponibilité."

    try:
        result=predict(text)
        session["_wp5_last"]=result
        score=result.get("frustration_score")
    except Exception:
        return transfer(session,"FRUSTRATION_DETECTOR_FAILURE",start)
    confirmation_metier = is_business_confirmation(
        text, session
    )

    if (
        result.get("frustration_detected")
        and confirmation_metier
    ):
        session["_wp5_last"] = {
            **result,
            "contextual_override": True
        }

        log(
            session,
            "CONTINUE",
            "BUSINESS_CONFIRMATION_PRIORITY",
            start,
            score
        )

        print("[WP7] Confirmation metier prioritaire")

    if (
        result.get("frustration_detected")
        and not confirmation_metier
    ):
        session.pop("_wp2_temporal_pending", None)
        st["phase"]="OFFERED"
        log(session,"OFFER_TRANSFER","SYSTEM_FRUSTRATION",start,score)
        return "Je suis désolé pour ce désagrément. Souhaitez-vous parler au secrétariat ?"
    try:
        answer=core(text,session)
    except Exception:
        return transfer(session,"TECHNICAL_FAILURE",start,score)
    if session.get("_wp7_route")=="HUMAN_TRANSFER":
        return transfer(session,"OUT_OF_SCOPE",start,score)
    if session.get("_wp7_status") in AMBIGUOUS:
        if st.get("clarification_pending",False):
            st["ambiguities"]+=1
        else:
            st["clarification_pending"]=True
            st["ambiguities"]=0
        if st["ambiguities"]>=CLARIFICATION_FAILURE_LIMIT:
            return transfer(session,"PERSISTENT_AMBIGUITY",start,score)
    else:
        st["ambiguities"]=0
        st["clarification_pending"]=False
    log(session,"CONTINUE","NORMAL_TURN",start,score)
    return answer
