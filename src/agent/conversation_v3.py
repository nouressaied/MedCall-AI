"""Conservative dialogue helpers; no database, models, or external calls."""
import re
from datetime import date, timedelta
from src.agent.confirmation import normaliser as norm

DAYS = ('lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche')
DAY = '(?:' + '|'.join(DAYS) + ')'
MONTHS = ('janvier','fevrier','mars','avril','mai','juin','juillet','aout','septembre','octobre','novembre','decembre')
MONTH = '(?:' + '|'.join(MONTHS) + ')'
WEEK = r'(?:la semaine prochaine|semaine prochaine|cette semaine|le reste de la semaine|reste de la semaine)'
EXCLUSIONS = rf'(?:sauf|excepte|hormis) (?:le )?{DAY}(?:(?: et | ou | )(?:le )?{DAY})*'
PERIOD = r'(?:le matin|matin|l apres midi|apres midi)'


def calendar_text(text):
    """Remove only trailing conventional politeness, not substantive clauses."""
    return re.sub(r"(?: (?:s il vous plait|s il te plait|si c est possible|si possible|merci))+$", "", norm(text))


def offered_weekday_reply(text):
    """A complete affirmative weekday preference, not an arbitrary keyword hit.

    The caller must bind this to the current offered calendar, never infer a
    date from a bare weekday alone. No negation, alternatives or mixed requests.
    """
    t = calendar_text(text)
    prefix = r"(?:(?:oui|d accord|tres bien) )?(?:(?:je (?:prefere|choisis|prends|veux|voudrais|souhaite)(?: venir)?|j ai dit|je voulais dire|plutot|si possible|si c est possible|pour moi|c est) )?"
    suffix = r"(?: (?:parfait(?:e)?|tres bien|ideal(?:e)?|est parfait(?:e)?|est tres bien|est ideal(?:e)?|me convient(?: tres bien| parfaitement)?|me conviendrait|me va(?: tres bien| parfaitement)?|m arrange(?: tres bien)?|serait (?:parfait(?:e)?|ideal(?:e)?|tres bien)|c est (?:parfait|tres bien|bon)|ca me convient|ca m arrange|ca me va)(?: pour moi)?| pour moi)?"
    moment = rf"(?:{PERIOD}|a (?:[01]?\d|2[0-3]) ?(?:h|heures?)(?: ?[0-5]\d)?)"
    m = re.fullmatch(rf"{prefix}(?:le )?(?P<day>{DAY})(?: (?P<moment>{moment}))?{suffix}", t)
    if not m:
        return None
    return m['day'] + (' ' + m['moment'] if m['moment'] else '')


def current_offered_days(booking):
    memory = getattr(booking, 'memoire', None)
    if (getattr(memory, 'booking_state', None) != 'EXAM_CONFIRMED'
            or not getattr(memory, 'exam_id', None)
            or getattr(booking, '_relative_exam_id', None) != memory.exam_id):
        return ()
    return tuple(getattr(booking, '_offered_days', ()) or ())


def day_ordinal(text):
    m = re.fullmatch(r"(?:je (?:choisis|prends|prefere|veux|voudrais) )?(?:le |la )?(premier|premiere|deuxieme|second|seconde|troisieme|quatrieme|cinquieme|sixieme|septieme)(?: jour| date)?", calendar_text(text))
    return {'premier':0,'premiere':0,'deuxieme':1,'second':1,'seconde':1,'troisieme':2,'quatrieme':3,'cinquieme':4,'sixieme':5,'septieme':6}[m[1]] if m else None


def _week_text(text):
    t = calendar_text(text)
    t = re.sub(r'^(?:(?:je prefere|je voudrais(?: venir)?|je souhaite(?: venir)?|je veux(?: venir)?|je vais(?: venir)?|tu veux|si possible|si c est possible|plutot) |(?:donne moi|donnez moi|propose moi|proposez moi|quels sont) (?:les )?(?:creneaux|jours|horaires)(?: disponibles)? )', '', t, count=1)
    return t


def week_preference(text):
    # Full grammar only: excluded weekdays are never a requested date.
    return bool(re.fullmatch(rf'{WEEK}(?: {EXCLUSIONS})?(?: {PERIOD})?|{EXCLUSIONS}', _week_text(text)))


def apply_week_preference(preferences, text):
    """Update the existing validated preference object, not the booking itself."""
    if not week_preference(text):
        raise ValueError('UNSUPPORTED_WEEK_PREFERENCE')
    t = _week_text(text)
    # Existing parser handles week and period. Extract exclusions explicitly
    # from the already validated clause, including comma-less STT lists.
    preferences.update(t)
    exclusion = re.search(rf'\b{EXCLUSIONS}\b', t)
    if exclusion:
        preferences.excluded_weekdays.update(DAYS.index(day) for day in re.findall(DAY, exclusion[0]))
    preferences.date = None


def split_exam_confirmation(text):
    m = re.fullmatch(r'(?:oui exactement|oui je confirme|oui|effectivement|tout a fait) (.+)', norm(text))
    if m and week_preference(m[1]):
        # Keep all words in the validated preference, no free-form affirmation.
        return _week_text(m[1])
    return None


def weekday_reference(text, today):
    """Return (recognized, date) for complete, unambiguous read-only date requests.
    Invalid or inconsistent explicit day/date => (True, None).
    """
    t = norm(text)
    t = re.sub(r'^(?:si c est possible|si possible|je voudrais|je veux prendre|je prefere|je souhaite) ', '', t, count=1)
    t = re.sub(r'^(?:le )', '', t)
    t = re.sub(r' (?:merci|s il vous plait)$', '', t)
    m = re.fullmatch(rf'({DAY}) prochain(?:e)?', t)
    if m:
        delta = (DAYS.index(m[1])-today.weekday()) % 7 or 7
        return True, today + timedelta(days=delta)
    m = re.fullmatch(rf'({DAY}) (?:le )?(\d{{1,2}}) ({MONTH})(?: (\d{{4}}))?', t)
    if not m:
        return False, None
    try:
        d = date(int(m[4] or today.year), MONTHS.index(m[3])+1, int(m[2]))
        if not m[4] and d < today:
            d = d.replace(year=today.year+1)
    except ValueError:
        return True, None
    return True, d if d.weekday() == DAYS.index(m[1]) else None


def weekday_with_hour(text, today):
    """Strict weekday/date plus one explicit hour, for search only."""
    t = norm(text)
    m = re.fullmatch(r"(.+?) a ([01]?\d|2[0-3]) ?(?:h|heures?)(?: ?([0-5]\d))?", t)
    if not m:
        return False, None, None
    recognized, day = weekday_reference(m[1], today)
    return recognized, day, f"{int(m[2]):02d}:{int(m[3] or 0):02d}" if recognized else None


def fasting_question(text):
    """Recognize food/preparation questions, not 'IRM du jeûne' STT errors."""
    t = norm(text)
    if re.search(r"\b(?:prendre (?:un |le |mon )?(?:rendez vous|rdv)|reserver|annuler|deplacer|modifier)\b", t):
        return False
    return bool(re.search(r"\b(?:a jeun(?:e)?|sans (?:rien )?manger|(?:petit )?dejeuner|"
                          r"(?:puis je|peux je|est ce que je peux|dois je|faut il) (?:manger|boire|jeuner)|"
                          r"consignes alimentaires|alimentation avant)\b", t))


def farewell(text):
    return bool(re.fullmatch(r"(?:merci(?: beaucoup)? c est tout|(?:(?:d accord|ok|tres bien) )?(?:merci(?: beaucoup)? )?(?:au revoir|bonne journee|bonne soiree|a bientot|a la prochaine)(?: merci(?: beaucoup)?)?)", norm(text)))


def period_preference(text):
    m = re.fullmatch(r"(?:oui(?: exactement| je confirme)? |je prefere |je prefererais |je veux |je voudrais |je souhaite |plutot |si possible )?(?:l |le )?(matin|apres midi)(?: merci)?", norm(text))
    return m[1] if m else None


def requested_date_change(text):
    t = norm(text)
    m = re.fullmatch(rf"(?:non )?(?:finalement )?(?:je (?:prefere|prefererais)|plutot|finalement) (?:le |a |au )?({DAY}(?: prochain(?:e)?| (?:le )?\d{{1,2}} {MONTH}(?: \d{{4}})?)?|demain|apres demain|\d{{1,2}} {MONTH}(?: \d{{4}})?)(?: ((?:l |le )?(?:matin|apres midi)|a (?:[01]?\d|2[0-3]) ?(?:h|heures?)(?: ?[0-5]\d)?))?", t)
    return ' '.join(p for p in m.groups() if p) if m else None


def name_hypothesis(text):
    t = norm(text)
    # Unclear verb + an explicit field: suggest rather than mutate the field.
    return bool(re.fullmatch(r"(?:non )?je (?:veux|voudrais|souhaite|vais) [a-z]+ (?:mon|le) (?:nom|prenom)", t))


def exam_reference(text):
    t = norm(text)
    # No new exam, medical advice or booking request may be swallowed here.
    if fasting_question(text) and not re.search(r"\b(?:irm|scanner|radiographie|radio|echographie|mammographie|doppler|genou|epaule|thorax|abdomen|bassin|rachis)\b", t):
        return True
    return bool(re.fullmatch(r'(?:(?:j ai dit|je vous ai demande) )?(?:et )?(?:combien (?:de temps )?dure (?:cet examen|ce dernier|il|elle)|combien de temps (?:il|elle) dure|quelle est (?:sa duree|la duree de cet examen)|(?:sa|la) duree|(?:est ce que |dois je |faut il )?(?:je dois |je dois etre |etre )?a jeun(?:e)?(?: pour cet examen)?|(?:et )?comment (?:se deroule|se passe) cet examen)(?: merci)?', t))


def courtesy(text):
    return norm(text) in {'merci','merci beaucoup','d accord merci','ok merci','tres bien merci','c est gentil merci'}


def abandon(text):
    return norm(text) in {'non non oubliez','non oubliez','non merci oubliez','oubliez merci','oubliez','oubliez ca','laissez tomber','laisser tomber','j abandonne','abandonner','stop','finalement je prefere annuler ma demande','je souhaite annuler ma demande', 'oubliez j ai annule', 'oubliez je veux annuler', 'non non je vous dis d annuler', 'je vous dis d annuler', 'j ai annule', 'j annule ma demande', 'annulez ma demande', 'je veux annuler ma demande'}


def new_booking_abandon(text):
    """Explicit abandonment of an unconfirmed new request, not a DB cancellation."""
    t = norm(text)
    if abandon(text):
        return True
    # Full utterance, only an unconfirmed request; no existing appointment target.
    if re.fullmatch(r"(?:non )?(?:finalement )?j ai change d avis (?:annulez|annule|abandonnez|j annule|je veux annuler|je souhaite annuler) (?:ma|cette|la) demande(?: merci| s il vous plait)?", t):
        return True
    if re.fullmatch(r"(?:non )?(?:finalement )?(?:(?:(?:je (?:veux|souhaite|voudrais|prefere) )?(?:annuler|abandonner)|annulez|annule|abandonnez|j annule) (?:ma|cette|la) demande(?: j ai change d avis)?|je ne souhaite plus reserver|je ne veux plus reserver)(?: merci| s il vous plait)?", t):
        return True
    return bool(re.fullmatch(r"(?:non(?: non)? )?(?:(?:je (?:veux|souhaite|prefere|voudrais) )?(?:annuler|abandonner)|annulez|abandonnez|j annule|je renonce|je laisse tomber)(?: (?:ma demande|cette demande|la demande|tout))?(?: merci| s il vous plait)?", t))



def strong_existing_anchor(text):
    """Unambiguous distinction from changing a still-unconfirmed new booking."""
    t = norm(text)
    return bool(re.search(r"\b(?:j ai (?:deja )?(?:un|mon) (?:rendez vous|rdv)|(?:rendez vous|rdv|reservation) (?:existant|existante|deja pris|deja prise|deja confirme|deja confirmee)|numero de reservation)\b", t))


def existing_followup(text):
    """Short follow-up after the safe identity-required guidance; never looks up a record."""
    t = norm(text)
    return bool(re.fullmatch(r'(?:mon numero (?:de reservation|de rendez vous) (?:est |c est )?|(?:le )?numero |reference )?\d{1,12}', t)
                or re.fullmatch(r'(?:je (?:veux|voudrais|souhaite) )?(?:le )?(?:deplacer|recaler|reporter|decaler|modifier|reprogrammer)(?: (?:a|pour|au) .{1,50})?', t))


def explicit_demo_cancel(text):
    """Recognize only affirmative explicit cancellation in the legacy demo flow."""
    t = norm(text)
    if re.search(r'\b(?:ne|pas|mais|peut etre|je ne sais pas|modifier|deplacer|reporter|decaler|recaler)\b', t):
        return False
    return bool(re.fullmatch(r'(?:bonjour )?(?:(?:je (?:veux|voudrais|souhaite|dois|prefere) )?annuler|annulez|supprimer) (?:mon|le) (?:rendez vous|rdv|reservation)(?: merci| s il vous plait)?', t))


def correction_target(text):
    """Conservative contextual intent, separate from a final yes/no."""
    t = norm(text)
    t = re.sub(r'^(?:non(?: non)? )?(?:(?:en fait|pardon|excusez moi) )?', '', t)
    fields = r"(?:nom et prenom|prenom et nom|nom|prenom|date|jour|heure|horaire|creneau|examen|cote)"
    patterns = (
        rf"(?:vous avez|tu as|j ai|on a) mal (?:interprete|compris|transcrit|entendu|dit|prononce) (?:mon|ma|le|la|l) ({fields})",
        rf"(?:(?:je me suis|vous vous etes|tu t es) trompe(?:e)? (?:de|d)|(?:je me suis|vous vous etes|tu t es) trompe(?:e)? sur (?:mon|ma|le|la|l)) ({fields})",
        rf"(?:ce n est pas|c est pas) (?:mon|ma|le bon|la bonne|le|la|l) ({fields})",
        rf"j ai donne (?:le mauvais|la mauvaise) ({fields})",
        rf"(?:vous avez|tu as|j ai) (?:deforme|ecorche|mal orthographie) (?:mon|ma|le|la|l) ({fields})",
        rf"(?:il y a|j ai fait) une erreur (?:sur|dans) (?:mon|ma|le|la|l) ({fields})",
        rf"(?:mon|ma|le|la|l) ({fields}) (?:est incorrecte?|est faux|est fausse|n est pas correct(?:e)?)",
        rf"(?:(?:je veux|je voudrais|je souhaite) )?(?:corriger|modifier|changer|redonner|repeter|epeler|saisir|ecrire) (?:mon|ma|le|la|l|de|d) ({fields})",
    )
    for pattern in patterns:
        m = re.fullmatch(pattern, t)
        if m:
            field = m[1]
            if 'nom' in field or 'prenom' in field: return 'name'
            if field in {'date','jour'}: return 'date'
            if field in {'heure','horaire','creneau'}: return 'time'
            return 'exam'
    if requested_date_change(text):
        return 'date'
    if re.fullmatch(r'(?:je prefere|je prefererais|plutot|finalement) (?:a )?(?:[01]?\d|2[0-3]) ?(?:h|heures?)(?: ?[0-5]\d)?', t):
        return 'time'
    if re.fullmatch(r'(?:(?:je crois que|je pense que) )?(?:je me suis trompe(?:e)?|tu t es trompe(?:e)?|vous vous etes trompe(?:e)?)|(?:vous avez|tu as|j ai) mal (?:compris|entendu|interprete|transcrit)|je me suis mal exprime(?:e)?|j ai fait une erreur|il y a une erreur|ce n est pas correct|ce n est pas ce que j ai dit|je voudrais corriger une information|quelque chose ne va pas|ce n est pas exact|ce n est pas ca|je veux corriger|je souhaite corriger|attendez|pardon', t):
        return 'unknown'
    # Uncertain STT or incomplete correction: request a field, never infer consent.
    if re.fullmatch(r"(?:(?:je crois que|je pense que) )?(?:je me suis|tu t es|vous vous etes) (?:trompe|trompee|trempe|trempee)(?: (?:dedans|de non|de mon|de|d|sur))?", t):
        return 'unknown'
    if re.fullmatch(r"je (?:vais|veux|voudrais|souhaite) (?:corriger|modifier|changer|redonner) (?:mon|ma|le|la|l)", t) or name_hypothesis(text):
        return 'unknown'
    return None


def name_correction(text):
    return correction_target(text) == 'name'


def uncertain_recap(text):
    """A negative or unclear answer is not consent to discard a draft."""
    t = norm(text)
    if new_booking_abandon(text) or strong_existing_anchor(text):
        return False
    return bool(re.match(r"^(?:non|finalement non|je ne confirme pas|je ne valide pas|je refuse|je ne (?:veux|souhaite|peux) pas confirmer|ce n est pas|c est pas)\b", t))


def name_retry(text):
    """Only use in a known name-collection state; no name or booking mutation."""
    t = norm(text)
    return keyboard_name_request(text) or correction_target(text) in {'name','unknown'} or t in {
        'pardon', 'attendez', 'je vais l epeler', 'je prefere l ecrire',
        'je vais le saisir au clavier', 'je prefere le saisir au clavier',
    }


def correction_context(text, dialogue):
    if dialogue is None:
        return False
    state = getattr(getattr(dialogue, 'memoire', None), 'booking_state', None)
    return state == 'AWAITING_CONFIRMATION' and bool(
        getattr(dialogue, '_v7_choose_field', False) or correction_target(text) or uncertain_recap(text))


def keyboard_name_request(text):
    return norm(text) in {'saisis au clavier', 'saisir au clavier', 'je veux saisir au clavier', 'je vais saisir au clavier', 'je souhaite saisir mon nom au clavier'}


def simple_calendar_reply(text, slots_available=0, days_available=0):
    """Complete calendar-only grammar. Does not authorize writes or infer dates."""
    from src.agent.availability_followup import parse_availability_followup
    t = calendar_text(text)
    if days_available and (day_ordinal(text) is not None or offered_weekday_reply(text) is not None):
        return True
    if week_preference(t) or period_preference(t) or parse_availability_followup(t):
        return True
    if re.fullmatch(rf"(?:(?:je prefere|je voudrais|je choisis|je veux) )?(?:le )?(?:{DAY}(?: prochain(?:e)?| (?:le )?\d{{1,2}} {MONTH}(?: \d{{4}})?)?|\d{{1,2}} {MONTH}(?: \d{{4}})?|demain|apres demain)(?: a (?:[01]?\d|2[0-3]) ?(?:h|heures?)(?: ?[0-5]\d)?| {PERIOD})?", t):
        return True
    return bool(slots_available and re.fullmatch(r"(?:(?:je (?:choisis|prends|confirme)|celui de|a) )?(?:(?:le |la )?(?:premier|premiere|deuxieme|second|seconde|troisieme)(?: (?:creneau|horaire|option))?|(?:[01]?\d|2[0-3]) ?(?:h|heures?)(?: ?[0-5]\d)?)(?: merci)?",t))


def compact_days(days):
    """Only collapse contiguous actual available dates; preserve gaps."""
    from src.agent.booking_dialogue import _date_orale
    days = sorted(set(days))
    if len(days) >= 3 and all(b-a == timedelta(days=1) for a,b in zip(days,days[1:])):
        first = _date_orale(days[0].isoformat())
        last = _date_orale(days[-1].isoformat())
        if (days[0].year,days[0].month)==(days[-1].year,days[-1].month):
            first = ' '.join(first.split()[:2])
        return 'du '+first+' au '+last
    return ', '.join(_date_orale(d.isoformat()) for d in days)
