import re
import unicodedata

from src.agent import wp7
# MEDCALL_COMMON_CONFIRMATION_V1
from src.agent.confirmation import decision_confirmation
from src.agent.availability_followup import parse_availability_followup


DAYS = (
    "lundi", "mardi", "mercredi",
    "jeudi", "vendredi", "samedi", "dimanche"
)

DAY_PATTERN = r"\b(?:" + "|".join(DAYS) + r")\b"

PERIOD_PATTERN = r"\b(?:matin|apres midi|soir)\b"

YES = {
    "oui", "oui merci", "oui je confirme",
    "je confirme", "c est exact", "oui c est ca"
}

NO = {
    "non", "non merci", "non ce n est pas ca"
}

ABANDON = {
    "annuler", "abandonner", "stop",
    "laisser tomber", "j abandonne"
}

KEY = "_wp2_temporal_pending"


def normaliser(text):
    t = unicodedata.normalize(
        "NFKD", str(text).casefold()
    )

    t = "".join(
        c for c in t
        if not unicodedata.combining(c)
    )

    return " ".join(
        re.sub(r"[^\w\s]", " ", t).split()
    )


def temporal_info(text):
    t = normaliser(text)

    days = re.findall(DAY_PATTERN, t)
    periods = re.findall(PERIOD_PATTERN, t)

    return {
        "days": days,
        "period": periods[0] if len(periods) == 1 else None
    }


def prompt_confirmation(pending):
    moment = pending["day"]

    if pending.get("period"):
        moment += " " + pending["period"].replace("apres midi", "apr\u00e8s-midi")

    return (
        f""
        f"Vous avez bien dit {moment} ?"
    )



# MEDCALL_TEMPORAL_SMART_V3

DAY_CONFIDENCE_THRESHOLD = 0.80


def jour_fiable(day, session):
    words = session.get("_wp2_stt_words") or []
    scores = []

    for item in words:
        if not isinstance(item, dict):
            continue

        word = normaliser(item.get("word", ""))

        if word != day:
            continue

        try:
            probability = float(item["probability"])

            if 0 <= probability <= 1:
                scores.append(probability)

        except (KeyError, TypeError, ValueError):
            continue

    if not scores:
        return False

    return min(scores) >= DAY_CONFIDENCE_THRESHOLD


def lecture_seule_temporelle(text, session):
    if session.get("cancellation"):
        return False

    booking = session.get("booking")
    memoire = getattr(booking, "memoire", None)

    if getattr(memoire, "booking_state", None) in {
        "EXAM_TO_CONFIRM",
        "EXAM_CONFIRMED",
        "SLOT_SELECTED",
        "AWAITING_CONFIRMATION",
    }:
        return False

    t = normaliser(text)

    if re.search(
        r"\b(?:reserv\w*|annul\w*|modifi\w*|"
        r"decal\w*|supprim\w*|confirm\w*|"
        r"prendre rendez vous|prendre un rendez vous|"
        r"fixer un rendez vous)\b", t
    ):
        return False

    return bool(re.search(
        r"\b(?:disponib\w*|libre|ouvert\w*|"
        r"ferme\w*|horaires?|travaille\w*|planning)\b",
        t
    ))

def confirmer_temporel(
    text, session, core, from_audio=False
):
    session.pop("_wp2_temporal_bypass", None)
    t = normaliser(text)
    pending = session.get(KEY)
    import os
    v4_enabled = lambda: os.getenv("MEDCALL_CONVERSATION_V4") == "1"
    if v4_enabled() and session.get("_existing_v4"):
        session.pop(KEY, None)
        return core(text, session)

    # MEDCALL_RELATIVE_CALENDAR_V1: read-only follow-ups must reach the
    # calendar dialogue, even if a previous weekday confirmation is pending.
    # Never bypass exam, patient-name, cancellation or final booking confirmation.
    memory = getattr(session.get('booking'), 'memoire', None)
    from src.agent.conversation_v3 import correction_context, new_booking_abandon, requested_date_change
    correction = correction_context(text, session.get('booking'))
    # Keep the prior conservative day check if Whisper explicitly reports a low score.
    date_change = requested_date_change(text) if correction else None
    days = temporal_info(text)['days'] if date_change else []
    if (from_audio and len(days) == 1 and not jour_fiable(days[0], session)):
        correction = False
    if not session.get('cancellation') and (correction
            or (getattr(memory, 'booking_state', None) in {'EXAM_TO_CONFIRM', 'EXAM_CONFIRMED', 'SLOT_SELECTED', 'AWAITING_CONFIRMATION'} and new_booking_abandon(text))):
        session.pop(KEY, None)
        return core(text, session)
    if (not session.get('cancellation')
            and getattr(memory, 'booking_state', None) == 'EXAM_CONFIRMED'
            and getattr(memory, 'exam_id', None)
            and parse_availability_followup(text) is not None):
        session.pop(KEY, None)
        session['_wp2_temporal_confirmed'] = False
        if from_audio or pending:
            session['_wp2_temporal_bypass'] = True
        return core(text, session)

    # MEDCALL_CONVERSATION_V3: structured preferences are not competing dates.
    from src.agent.conversation_v3 import split_exam_confirmation, week_preference, weekday_reference, abandon, existing_followup
    from datetime import datetime
    from zoneinfo import ZoneInfo
    state = getattr(memory, "booking_state", None)
    if (not session.get("cancellation") and state in {None, "IDLE", "CONFIRMED"}
            and session.get("existing_appointment_guidance") and existing_followup(text)):
        session.pop(KEY, None)
        return core(text, session)
    if (not session.get("cancellation") and session.get("booking_clarification_pending") and abandon(text)):
        session.pop(KEY, None)
        return core(text, session)
    if not session.get("cancellation") and getattr(memory, "exam_id", None):
        if (state == "EXAM_TO_CONFIRM" and split_exam_confirmation(text)) or (state == "EXAM_CONFIRMED" and week_preference(text)) or (state in {"EXAM_TO_CONFIRM", "EXAM_CONFIRMED", "SLOT_SELECTED", "AWAITING_CONFIRMATION"} and abandon(text)):
            session.pop(KEY, None)
            session["_wp2_temporal_confirmed"] = False
            return core(text, session)
        if state == "EXAM_CONFIRMED":
            from src.agent.conversation_v3 import offered_weekday_reply, current_offered_days
            canonical_day = offered_weekday_reply(text) if current_offered_days(session.get('booking')) else None
            if v4_enabled() and canonical_day is not None:
                # Read-only search; retain confirmation for explicit low STT confidence.
                day = canonical_day.split()[0]
                scores_present = any(normaliser(w.get('word', '')) == day for w in session.get('_wp2_stt_words', []) if isinstance(w, dict))
                if from_audio and scores_present and not jour_fiable(day, session):
                    session[KEY] = {'text': canonical_day, 'day': day,
                        'period': temporal_info(canonical_day)['period'], 'attempts': 0}
                    session['_wp7_status'] = 'TEMPORAL_CONFIRMATION_REQUIRED'
                    return prompt_confirmation(session[KEY])
                session.pop(KEY, None)
                return core(canonical_day, session)
            if v4_enabled() and getattr(session.get('booking'), '_offered_days', ()) and re.fullmatch(r"(?:(?:je prefere|je voudrais|je choisis|je veux) )?(?:le )?(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)(?: (?:(?:l )?apres midi|(?:le )?matin|a \d{1,2} (?:h|heures?)(?: \d{1,2})?))?", t):
                session.pop(KEY, None)
                return core(text, session)
            today = datetime.now(ZoneInfo("Africa/Tunis")).date()
            from src.agent.conversation_v3 import weekday_with_hour
            recognized, day, hour = weekday_with_hour(text, today)
            if recognized and day is not None and from_audio and not jour_fiable(DAYS[day.weekday()], session):
                recognized = False  # Keep low-confidence audio confirmation.
            if not recognized:
                recognized, day = weekday_reference(text, today)
            if recognized:
                if day is None:
                    session.pop(KEY, None)
                    session["_wp7_status"] = "DATE_CLARIFICATION_REQUIRED"
                    return "Le jour et la date ne correspondent pas. Quelle date souhaitez-vous exactement ?"
                # Read-only search, full date recapped before any final write.
                session.pop(KEY, None)
                session["_wp2_temporal_confirmed"] = False
                return core(text, session)

    if pending:
        from src.agent.conversation_v3 import period_preference
        period = period_preference(text)
        if period and t.startswith('oui ') and not pending.get('awaiting_correction'):
            original = pending['text']
            # A newly specified period supersedes the previous period/hour, not the date.
            original = re.sub(r"\b(?:l['’]?)?(?:apr[eè]s[- ]midi|matin|soir)\b", '', original, flags=re.I)
            original = re.sub(r"\b(?:à|a)\s+(?:[01]?\d|2[0-3])\s*(?:h(?:eures?)?)(?:\s*[0-5]\d)?\b", '', original, flags=re.I)
            session.pop(KEY, None)
            session['_wp2_temporal_confirmed'] = True
            return core(original.strip(' ,.!') + ' ' + period, session)

        if t in ABANDON:
            session.pop(KEY, None)
            session["_wp7_status"] = "TEMPORAL_CONFIRMATION_CANCELLED"

            return (
                "D'accord, je ne poursuis pas "
                "cette demande de date."
            )

        # MEDCALL_TEMPORAL_REFUSAL_V2
        if decision_confirmation(t, "temporal") == "YES" and pending.get("awaiting_correction"):
            pending["attempts"] += 1

            if pending["attempts"] >= 2:
                import time
                session.pop(KEY, None)
                return wp7.transfer(
                    session,
                    "TEMPORAL_AMBIGUITY",
                    time.monotonic()
                )

            session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

            return "Quel autre jour préférez-vous ?"

        if decision_confirmation(t, "temporal") == "YES":
            original = pending["text"]

            session.pop(KEY, None)

            session["_wp2_temporal_confirmed"] = True

            return core(original, session)

        if decision_confirmation(t, "temporal") == "NO":
            pending["awaiting_correction"] = True
            pending["attempts"] += 1

            if pending["attempts"] >= 2:
                import time
                session.pop(KEY, None)
                return wp7.transfer(
                    session,
                    "TEMPORAL_AMBIGUITY",
                    time.monotonic()
                )

            session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

            return "Quel jour souhaitez-vous exactement ?"

        correction = re.fullmatch(
            r"(?:(?:non|plutot|je voulais dire|c est)\s+)*"
            r"(?:(?:le)\s+)?"
            r"(" + "|".join(DAYS) + r")"
            r"(?:\s+(matin|apres midi|soir))?"
            r"(?:\s+(?:merci|s il vous plait))?",
            t
        )

        if correction:

            old_day = pending["day"]
            new_day = correction.group(1)

            pending["text"] = re.sub(
                r"\b" + old_day + r"\b",
                new_day,
                pending["text"],
                count=1,
                flags=re.IGNORECASE
            )

            pending["day"] = new_day
            pending["awaiting_correction"] = False
            pending["attempts"] = 0

            new_period = correction.group(2)

            if new_period:

                old_period = pending.get("period")

                if old_period:
                    pattern = old_period.replace(
                        "apres midi", r"apr[eè]s[- ]midi"
                    )

                    pending["text"] = re.sub(
                        pattern,
                        new_period,
                        pending["text"],
                        count=1,
                        flags=re.IGNORECASE
                    )

                else:
                    pending["text"] = re.sub(
                        r"\b" + new_day + r"\b",
                        new_day + " " + new_period,
                        pending["text"],
                        count=1,
                        flags=re.IGNORECASE
                    )

                pending["period"] = new_period

            session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

            return prompt_confirmation(pending)

        pending["attempts"] += 1

        if pending["attempts"] >= 2:
            import time

            session.pop(KEY, None)

            return wp7.transfer(
                session,
                "TEMPORAL_AMBIGUITY",
                time.monotonic()
            )

        session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

        return (
            "Pouvez-vous me préciser le jour souhaité ?"
        )

    if not from_audio:
        return core(text, session)

    info = temporal_info(text)

    if not info["days"]:
        return core(text, session)

    if len(info["days"]) != 1:
        session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

        return (
            "Plusieurs jours ont été entendus. "
            "Pouvez-vous reformuler votre demande ?"
        )


    # Skip extra confirmation only for read-only requests
    # when the recognized weekday has sufficient confidence.

    if (
        lecture_seule_temporelle(text, session)
        and jour_fiable(info["days"][0], session)
    ):
        session["_wp2_temporal_confirmed"] = False
        session["_wp2_temporal_bypass"] = True
        return core(text, session)

    pending = {
        "text": text,
        "day": info["days"][0],
        "period": info["period"],
        "attempts": 0
    }

    session[KEY] = pending
    session["_wp2_temporal_confirmed"] = False
    session["_wp7_status"] = "TEMPORAL_CONFIRMATION_REQUIRED"

    return prompt_confirmation(pending)
