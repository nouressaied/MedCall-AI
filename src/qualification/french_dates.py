
"""Extraction partagee des dates explicites en francais."""

import re
import unicodedata
from datetime import datetime

MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12
}

DAY_WORDS = """
un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|
onze|douze|treize|quatorze|quinze|seize|
dix sept|dix huit|dix neuf|vingt|vingt et un|
vingt deux|vingt trois|vingt quatre|vingt cinq|
vingt six|vingt sept|vingt huit|vingt neuf|
trente|trente et un
"""

DAYS = {
    word.strip(): i
    for i, word in enumerate(
        DAY_WORDS.split("|"), start=1
    )
}

DAYS["premier"] = 1
DAYS["1er"] = 1


def normalize_date_text(text):
    text = unicodedata.normalize(
        "NFD", str(text or "").casefold()
    )

    text = "".join(
        c for c in text
        if not unicodedata.combining(c)
    )

    text = re.sub(r"[^\w\s]", " ", text)

    return " ".join(text.split())


def extraire_date_explicite(texte, reference):

    raw = str(texte or "")
    today = reference.date()

    # Dates numeriques ISO et francaises.
    iso = re.search(
        r"\b(\d{4})-(\d{2})-(\d{2})\b",
        raw
    )

    fr = re.search(
        r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b",
        raw
    )

    try:
        if iso:
            return datetime(
                int(iso[1]), int(iso[2]), int(iso[3])
            ).date().isoformat()

        if fr:
            return datetime(
                int(fr[3]), int(fr[2]), int(fr[1])
            ).date().isoformat()

    except ValueError:
        return "INVALID_DATE"

    # Dates avec le nom du mois.
    q = normalize_date_text(texte)

    day_pattern = "|".join(
        re.escape(word)
        for word in sorted(DAYS, key=len, reverse=True)
    )

    month_pattern = "|".join(MONTHS)

    match = re.search(
        rf"\b(\d{{1,2}}(?:er)?|{day_pattern})"
        rf"\s+({month_pattern})"
        rf"(?:\s+(\d{{4}}))?\b",
        q
    )

    if not match:
        return None

    day_text, month_text, year_text = match.groups()

    if day_text.isdigit():
        day = int(day_text)
    else:
        day = DAYS.get(day_text)

    if day is None:
        return "INVALID_DATE"

    month = MONTHS[month_text]
    year = int(year_text) if year_text else today.year

    try:
        target = datetime(year, month, day).date()

        # Sans annee explicite : prochaine occurrence.
        if not year_text and target < today:
            target = datetime(year + 1, month, day).date()

        return target.isoformat()

    except ValueError:
        return "INVALID_DATE"
