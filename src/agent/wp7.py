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
            "status":status if status in AMBIGUOUS or status in {"EXAM_TO_CONFIRM","SLOTS_PROPOSED","CONFIRMED","DATE_PREFERENCE_REQUIRED","AWAITING_CONFIRMATION","PREEXAM_SAFETY_REQUIRED","PREEXAM_SCRIPT_COMPLETED"} else None,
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
    session.pop("_preexam_safety", None)
    # MEDCALL_WP2_CLEAR_TEMPORAL_PENDING
    session.pop("_wp2_temporal_pending", None)
    # The wrapper blocks further actions even if booking memory remains.
    session["cancellation"]=None
    session.pop("_existing_v4", None)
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
    return "Très bien, votre demande est orientée vers le secrétariat. Merci de votre patience."

def audio_failure(session):
    start=time.monotonic()
    st=state(session)
    for key in ("_wp7_status","_wp7_route","_wp7_exam","_wp7_confidence"):
        session[key]=None
    if st["phase"]=="TRANSFERRED":
        return "Le transfert est déjà simulé. Commencez une nouvelle conversation pour reprendre."
    st["audio_failures"]+=1
    if st["audio_failures"]>=LIMIT:
        from src.agent.preexam_safety import pending as preexam_pending
        if preexam_pending(session):
            return transfer(session,"PREEXAM_AUDIO_UNCERTAIN",start)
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
    # Explicit keyboard name input is data, not a free-form dialogue turn.
    # It still passes the safety filter and the ordinary exact-match lookup.
    if session.get("_wp7_typed_name"):
        flow = session.get("_existing_v4")
        memory = getattr(session.get("booking"), "memoire", None)
        in_name = (flow.get("step") == "NAME" if flow else
                   getattr(memory, "booking_state", None) == "SLOT_SELECTED")
        if in_name and not cancellation:
            from src.agent.booking_dialogue import _nom_reservation
            name = _nom_reservation(text)
            # Do not suppress explicit frustration or a conversational request.
            if name and not re.search(r"\b(?:je|vous|tu|nous|pas|non|oui|frustrant|frustre|frustree|nul|nulle|marre|annuler|annule|deplacer|rendez|scanner|irm|radiographie|echographie)\b", norm(name)):
                return True
    if session.get("_existing_v4"):
        from src.agent.existing_v4 import business_reply
        if business_reply(text, session):
            return True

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

    from src.agent.conversation_v3 import split_exam_confirmation, week_preference, abandon, courtesy, keyboard_name_request, period_preference
    if not cancellation:
        if (booking_state == 'EXAM_CONFIRMED' and getattr(memory, 'date', None)
                and period_preference(text)):
            return True
        pending = session.get('_wp2_temporal_pending')
        if pending and not pending.get('awaiting_correction'):
            if period_preference(text) and norm(text).startswith('oui '):
                return True
        if booking_state == "SLOT_SELECTED" and keyboard_name_request(text):
            return True
        if booking_state == "EXAM_TO_CONFIRM" and split_exam_confirmation(text):
            return True
        if booking_state == "EXAM_CONFIRMED":
            from src.agent.conversation_v3 import simple_calendar_reply, current_offered_days
            if simple_calendar_reply(text, len(getattr(booking, "creneaux_proposes", []) or []),
                                     len(current_offered_days(booking))):
                return True
        if (booking_state in {"EXAM_TO_CONFIRM", "EXAM_CONFIRMED", "SLOT_SELECTED", "AWAITING_CONFIRMATION"}
                or session.get("booking_clarification_pending")) and abandon(text):
            return True
        if courtesy(text):
            return True

    # MEDCALL_CONTEXTUAL_SLOT_CHOICE_V2
    # Only unambiguous ordinal acceptance among actually proposed slots.
    slots = getattr(booking, "creneaux_proposes", None)
    if booking_state == "EXAM_CONFIRMED" and isinstance(slots, list) and slots:
        if re.fullmatch(r"(?:aucun(?: de ces| des)?(?: creneaux| horaires| options)? ne me convient|ces (?:creneaux|horaires) ne me conviennent pas|pas ces horaires)", norm(text)):
            return True
        choice = re.fullmatch(
            r"(?:je (?:choisis|prends) )?(?:le |la )?"
            r"(premier|premiere|deuxieme|second|seconde|troisieme)"
            r"(?: (?:creneau|horaire|option))?"
            r"(?: (?:(?:me )?convient(?: parfaitement| tres bien)?|me conviendrait|c est parfait|est parfait(?:e)?|est tres bien|me va(?: tres bien| parfaitement)?))?"
            r"(?: merci)?", norm(text)
        )
        if choice:
            index = {"premier": 0, "premiere": 0, "deuxieme": 1,
                     "second": 1, "seconde": 1, "troisieme": 2}[choice.group(1)]
            if index < len(slots):
                return True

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
    # An explicit farewell is a no-write action; safety and human requests above win.
    from src.agent.conversation_v3 import farewell
    if farewell(text):
        clear_pending(session)
        memory = getattr(session.get('booking'), 'memoire', None)
        if memory is not None and callable(getattr(memory, 'reset_booking', None)):
            memory.reset_booking()
        st.update(phase='CLOSED', ambiguities=0, clarification_pending=False)
        log(session, 'CONTINUE', 'FAREWELL', start)
        return 'Merci de votre appel, bonne journée et à bientôt. Au revoir !'
    if st['phase'] == 'CLOSED':
        return 'Cet appel est terminé. Vous pouvez démarrer une nouvelle conversation.'
    # V5: explicit abandonment of a pending workflow is not frustration.
    # Never use this for a completed appointment or an actual cancellation write.
    from src.agent.conversation_v3 import abandon, new_booking_abandon
    memory = getattr(session.get("booking"), "memoire", None)
    pending_booking = (getattr(memory, "booking_state", None) in {
        "EXAM_TO_CONFIRM", "EXAM_CONFIRMED", "SLOT_SELECTED", "AWAITING_CONFIRMATION"
    } or session.get("booking_clarification_pending"))
    if ((session.get("_existing_v4") and abandon(text))
            or (not session.get("_existing_v4") and pending_booking and not session.get("cancellation") and new_booking_abandon(text))):
        st["phase"] = "ACTIVE"
        st["ambiguities"] = 0
        st["clarification_pending"] = False
        session.pop("_wp2_temporal_pending", None)
        try:
            answer = core(text, session)
        except Exception:
            return transfer(session, "TECHNICAL_FAILURE", start)
        session.pop("_preexam_safety", None)
        log(session, "CONTINUE", "PENDING_REQUEST_ABANDONED", start)
        return answer
    # Fixed pre-exam script: security, explicit human requests, and abandonment
    # have already won. A negative answer is consumed only by this script.
    from src.agent import preexam_safety as preexam
    if preexam.enabled(session):
        d, m = preexam.current(session)
        if d is None:
            session.pop(preexam.KEY, None)
        elif not preexam.matching(session):
            st["phase"] = "ACTIVE"
            answer = preexam.begin(session)
            log(session, "CONTINUE", "PREEXAM_SCRIPT_REQUIRED", start)
            return answer
        elif preexam.pending(session):
            try:
                result = predict(text)
                session["_wp5_last"] = result
                score = result.get("frustration_score")
            except Exception:
                return transfer(session, "FRUSTRATION_DETECTOR_FAILURE", start)
            if not preexam.negative(text, session):
                retry = preexam.retry_uncertain_negative(text, session)
                if retry is not None:
                    log(session, "CLARIFY", "PREEXAM_NEGATIVE_RETRY", start, score)
                    return retry
                return transfer(session, "PREEXAM_POSITIVE_OR_UNCERTAIN", start, score)
            answer = preexam.accept_negative(session)
            log(session, "CONTINUE", "PREEXAM_SCRIPT_COMPLETED" if preexam.passed(session) else "PREEXAM_SCRIPT_REQUIRED", start, score)
            return answer
        original_core = core
        def core(message, context):
            return preexam.after_core(context, original_core(message, context))
    # Explicit correction of a pending name, never a database write.
    from src.agent.conversation_v3 import correction_context, correction_target, uncertain_recap, name_retry
    from src.agent.corrections_v7 import FIELDS
    uncertain_without_explicit_anger = uncertain_recap(text) and not re.search(
        r"\b(?:nul(?:le)?s?|incompetent(?:e)?s?|frustrant(?:e)?|frustre(?:e)?|marre|insupportable|vous ne comprenez rien|tu ne comprends rien)\b", t)
    explicit_anger = bool(re.search(r"\b(?:nul(?:le)?s?|incompetent(?:e)?s?|frustrant(?:e)?|frustre(?:e)?|marre|insupportable|vous ne comprenez rien|tu ne comprends rien)\b", t))
    from src.agent.confirmation import decision_confirmation
    field_reply = (getattr(session.get('booking'), '_v7_choose_field', False)
                   and decision_confirmation(text, 'general') in {'YES','NO'})
    correction_priority = (not explicit_anger and (field_reply or correction_target(text) or uncertain_without_explicit_anger or re.sub(r"^(?:le|la|l|mon|ma) ", "", t) in FIELDS
                           or t in {"oui", "oui je confirme", "non", "non merci"}))
    if (not session.get("cancellation") and not session.get("_existing_v4")
            and correction_context(text, session.get("booking")) and correction_priority):
        st["phase"] = "ACTIVE"
        st["ambiguities"] = 0
        st["clarification_pending"] = False
        from src.agent.conversation_v3 import requested_date_change
        if not requested_date_change(text):
            session.pop("_wp2_temporal_pending", None)
        session.pop("_wp5_last", None)
        try:
            answer = core(text, session)
        except Exception:
            return transfer(session, "TECHNICAL_FAILURE", start)
        log(session, "CONTINUE", "BOOKING_CORRECTION", start)
        return answer
    # A known name field: offer a retry without treating a correction as a name.
    if (not session.get("cancellation") and name_retry(text)
            and ((session.get("_existing_v4") or {}).get("step") == "NAME"
                 or (not session.get("_existing_v4") and getattr(memory, "booking_state", None) == "SLOT_SELECTED"))):
        st["phase"] = "ACTIVE"
        st["ambiguities"] = 0
        st["clarification_pending"] = False
        session.pop("_wp2_temporal_pending", None)
        session.pop("_wp5_last", None)
        log(session, "CONTINUE", "NAME_RETRY", start)
        return "Bien sûr. Redonnez-moi votre nom et prénom, ou saisissez-les au clavier."
    if st["phase"]=="OFFERED":
        flow = session.get('_existing_v4') or {}
        from src.agent.conversation_v3 import current_offered_days, offered_weekday_reply
        calendar_resume = (not flow and not session.get('cancellation')
                           and current_offered_days(session.get('booking'))
                           and offered_weekday_reply(text) is not None)
        if ((flow.get('step') in {'CONFIRM_CANCEL', 'CONFIRM_MOVE'} or calendar_resume)
                and transfer_decision(t) == 'UNKNOWN' and is_business_confirmation(text, session)):
            st['phase'] = 'ACTIVE'
            log(session, 'RESUME', 'EXPLICIT_BUSINESS_CONFIRMATION', start)
        elif transfer_decision(t) == "YES":
            return transfer(session,"FRUSTRATION_ACCEPTED",start)
        elif transfer_decision(t) == "NO":
            st["phase"]="ACTIVE"
            log(session,"RESUME","TRANSFER_DECLINED",start)
            if getattr(memory, "booking_state", None) == "EXAM_CONFIRMED" and not session.get("_existing_v4") and not session.get("cancellation"):
                return "Bien sûr, poursuivons votre réservation. Quel jour ou quelle période vous conviendrait ?"
            return "Bien sûr, poursuivons. Comment puis-je vous aider ?"
        else:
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
        return "Je comprends. Souhaitez-vous parler au secrétariat ?"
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
    log(session,"CONTINUE","PREEXAM_SCRIPT_REQUIRED" if session.get("_wp7_status") == "PREEXAM_SAFETY_REQUIRED" else "NORMAL_TURN",start,score)
    return answer
