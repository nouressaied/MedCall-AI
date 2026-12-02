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

    # MEDCALL_RELATIVE_CALENDAR_V1: read-only follow-ups must reach the
    # calendar dialogue, even if a previous weekday confirmation is pending.
    # Never bypass exam, patient-name, cancellation or final booking confirmation.
    memory = getattr(session.get('booking'), 'memoire', None)
    if (not session.get('cancellation')
            and getattr(memory, 'booking_state', None) == 'EXAM_CONFIRMED'
            and getattr(memory, 'exam_id', None)
            and parse_availability_followup(text) is not None):
        session.pop(KEY, None)
        session['_wp2_temporal_confirmed'] = False
        if from_audio or pending:
            session['_wp2_temporal_bypass'] = True
        return core(text, session)

    if pending:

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
