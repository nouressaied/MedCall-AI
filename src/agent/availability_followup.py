"""Deterministic, read-only calendar follow-ups; no model or storage import."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
import re
import unicodedata

DAYS = ('lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche')
MONTHS = ('janvier','fevrier','mars','avril','mai','juin','juillet','aout','septembre','octobre','novembre','decembre')
DAY = '(?:' + '|'.join(DAYS) + ')'
MONTH = '(?:' + '|'.join(MONTHS) + ')'
NUMDATE = r'(?:\d{4} \d{1,2} \d{1,2}|\d{1,2} \d{1,2}(?: \d{4})?)'
NAMED = rf'\d{{1,2}}(?:er)? {MONTH}(?: \d{{4}})?'
TARGET = rf'(?:{DAY} (?:{NAMED}|{NUMDATE})|{NAMED}|{NUMDATE}|{DAY})'
ITEM = (r'(?:(?:les |des |vos |la |le |un |une )?'
        r'(?:premier(?:e)? (?:creneau|rendez vous|disponibilite)(?: disponible)?|'
        r'(?:prochains? |prochaines? )?(?:creneaux?|disponibilites?|dates?|jours?|horaires?)'
        r'(?: disponibles?| libres?| possibles?)?))')
PREFIX = (r'^(?:(?:oui|d accord|bien sur) )?'
          r'(?:(?:donne(?:z)? moi|propose moi|proposez moi|'
          r'indique moi|indiquez moi|montre moi|montrez moi|'
          r'je veux(?: connaitre)?|je voudrais(?: connaitre)?|je souhaite(?: connaitre)?|'
          r'quels sont|quelles sont|quel est|quelle est|'
          r'pouvez vous me (?:donner|proposer|indiquer)|'
          r'y a t il|est ce que vous avez) )?')
WINDOW_DAYS = 30


def normalize(text):
    t = unicodedata.normalize('NFKD', str(text or '').casefold())
    return ' '.join(re.sub(r'[^a-z0-9 ]', ' ', ''.join(c for c in t if not unicodedata.combining(c))).split())


@dataclass(frozen=True)
class AvailabilityRequest:
    relation: str  # AFTER, FROM, BEFORE, NEXT, REPEAT
    target: str | None = None
    mode: str = 'slots'  # slots, days, first


def _mode(item):
    if re.search(r'\bpremier(?:e)?\b', item):
        return 'first'
    if re.search(r'\b(?:dates?|jours?)\b', item):
        return 'days'
    return 'slots'


def parse_availability_followup(text):
    """Match complete calendar requests only; do not swallow mixed intents."""
    t = normalize(text)
    t = re.sub(r' (?:si c est possible|si possible|s il vous plait|merci)$', '', t)
    t = re.sub(PREFIX, '', t, count=1)
    m = re.fullmatch(rf'(?:(?P<item>{ITEM}) )?(?P<rel>apres|avant|a partir (?:de|du|d)|ulterieur(?:e?s?) (?:a|au|que)) (?:le )?(?P<target>{TARGET})', t)
    if m:
        rel = m['rel']
        relation = 'BEFORE' if rel == 'avant' else 'FROM' if rel.startswith('a partir') else 'AFTER'
        return AvailabilityRequest(relation, m['target'], _mode(m['item'] or ''))
    if re.fullmatch(r'(?:les |des )?(?:jours|dates|creneaux) suivant(?:e?s?)(?: disponibles?)?', t):
        return AvailabilityRequest('NEXT', mode=_mode(t))
    if re.fullmatch(ITEM, t) and re.search(r'\b(?:disponib\w*|libres?|possibles?|prochain\w*|premier\w*)\b', t):
        return AvailabilityRequest('REPEAT', mode=_mode(t))
    return None


def resolve_reference(target, anchor, today):
    """A bare weekday must identify a remembered date; never guess a week."""
    t = normalize(target)
    weekday = None
    if t.split() and t.split()[0] in DAYS:
        weekday = DAYS.index(t.split()[0])
        t = ' '.join(t.split()[1:])
    if not t:
        if anchor and weekday is not None and anchor.weekday() == weekday:
            return anchor
        raise ValueError('WEEKDAY_NEEDS_DATE')
    named = re.fullmatch(rf'(\d{{1,2}})(?:er)? ({MONTH})(?: (\d{{4}}))?', t)
    numeric = re.fullmatch(r'(\d{1,2}) (\d{1,2})(?: (\d{4}))?', t)
    iso = re.fullmatch(r'(\d{4}) (\d{1,2}) (\d{1,2})', t)
    if named:
        day, month, year = int(named[1]), MONTHS.index(named[2])+1, named[3]
    elif numeric:
        day, month, year = int(numeric[1]), int(numeric[2]), numeric[3]
    elif iso:
        year, month, day = iso[1], int(iso[2]), int(iso[3])
    else:
        raise ValueError('INVALID_DATE')
    if year:
        resolved = date(int(year), month, day)
    elif anchor and (anchor.day, anchor.month) == (day, month):
        resolved = anchor
    else:
        # Preserve the ordinary current-year convention. The user can supply
        # a year explicitly; a conflicting weekday always triggers clarification.
        resolved = date(today.year, month, day)
    if weekday is not None and resolved.weekday() != weekday:
        raise ValueError('WEEKDAY_DATE_MISMATCH')
    return resolved


def make_window(request, today, anchor=None, previous=None, offered_days=(), failed_date=False):
    """Return inclusive (start, end), and the reference date. Max 30 days."""
    if request.relation in {'AFTER','FROM','BEFORE'}:
        reference = resolve_reference(request.target, anchor, today)
        if request.relation == 'BEFORE':
            return today, min(today+timedelta(days=WINDOW_DAYS-1), reference-timedelta(days=1)), reference
        start = max(today, reference + timedelta(days=request.relation == 'AFTER'))
    elif request.relation == 'NEXT':
        reference = max(offered_days) if offered_days else anchor
        if reference is None:
            raise ValueError('REFERENCE_REQUIRED')
        start = max(today, reference + timedelta(days=1))
    elif previous:
        return max(today, previous[0]), previous[1], anchor
    elif failed_date and anchor:
        reference = anchor
        start = max(today, anchor+timedelta(days=1))
    else:
        reference = anchor
        start = max(today, anchor) if anchor else today
        if anchor:
            return start, anchor, reference
    return start, start+timedelta(days=WINDOW_DAYS-1), reference


def choose_offered_day(text, offered_days):
    """Only interpret a bare weekday or ordinal relative to displayed days."""
    t = normalize(text)
    m = re.fullmatch(rf'(?:(?:je prefere|je veux|je voudrais) )?(?:le |la )?({DAY}|premier|premiere|deuxieme|second|seconde|troisieme)(?: jour| date)?', t)
    if not m:
        return False, None
    value = m[1]
    if value in DAYS:
        matches = [d for d in offered_days if d.weekday() == DAYS.index(value)]
        return True, matches[0] if len(matches) == 1 else None
    index = {'premier':0,'premiere':0,'deuxieme':1,'second':1,'seconde':1,'troisieme':2}[value]
    return True, offered_days[index] if index < len(offered_days) else None
