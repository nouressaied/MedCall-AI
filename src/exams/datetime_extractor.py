import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo('Africa/Tunis')

WEEKDAYS = {
    'lundi': 0, 'monday': 0, 'mardi': 1, 'tuesday': 1,
    'mercredi': 2, 'wednesday': 2, 'jeudi': 3, 'thursday': 3,
    'vendredi': 4, 'friday': 4, 'samedi': 5, 'saturday': 5,
    'dimanche': 6, 'sunday': 6,
}

MONTHS = {
    'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4,
    'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8,
    'septembre': 9, 'octobre': 10, 'novembre': 11, 'decembre': 12,
}

UNITS = {
    'zero': 0, 'un': 1, 'une': 1, 'deux': 2, 'trois': 3,
    'quatre': 4, 'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8,
    'neuf': 9, 'dix': 10, 'onze': 11, 'douze': 12,
    'treize': 13, 'quatorze': 14, 'quinze': 15,
    'seize': 16, 'dix sept': 17, 'dix huit': 18,
    'dix neuf': 19,
}
TENS = {'vingt': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50}


def normaliser(texte):
    texte = str(texte or '').lower()
    texte = ''.join(c for c in unicodedata.normalize('NFD', texte)
                    if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', texte.replace('’', ' ').replace("'", ' ').replace('-', ' ')).strip()


def convertir_nombre(texte):
    """Convertit une valeur numérique ou un nombre français de 0 à 59."""
    valeur = normaliser(texte)
    if valeur.isdigit():
        n = int(valeur)
        return n if 0 <= n <= 59 else None
    if valeur in UNITS:
        return UNITS[valeur]
    if valeur in TENS:
        return TENS[valeur]
    # vingt et un, trente deux, cinquante neuf...
    m = re.fullmatch(r'(vingt|trente|quarante|cinquante)(?: et)? (.+)', valeur)
    if m and m.group(2) in UNITS and 1 <= UNITS[m.group(2)] <= 9:
        return TENS[m.group(1)] + UNITS[m.group(2)]
    return None


def _date_future(jour, mois, annee, reference):
    try:
        return datetime(annee, mois, jour).date()
    except ValueError:
        return None


def extraire_date_heure(texte, maintenant=None):
    """Extrait date ISO et heure HH:MM des formulations courantes FR/EN.

    Les dates relatives sont calculées à l'instant du message. Une date
    fournie sans année correspond à la prochaine occurrence de ce jour/mois.
    Retourne {'date': None|str, 'time': None|str}.
    """
    if not texte or not texte.strip():
        return {'date': None, 'time': None}

    texte = normaliser(texte)
    maintenant = maintenant or datetime.now(TIMEZONE)
    if maintenant.tzinfo is None:
        maintenant = maintenant.replace(tzinfo=TIMEZONE)
    aujourd_hui = maintenant.astimezone(TIMEZONE).date()
    date_detectee = None
    heure_detectee = None

    # Date au format numérique : 18/11/2026, 18-11-2026 ou 18/11.
    m = re.search(r'\b(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(\d{4}))?\b', texte)
    if m:
        jour, mois = int(m.group(1)), int(m.group(2))
        annee = int(m.group(3)) if m.group(3) else aujourd_hui.year
        date_detectee = _date_future(jour, mois, annee, aujourd_hui)
        if date_detectee and not m.group(3) and date_detectee < aujourd_hui:
            date_detectee = _date_future(jour, mois, annee + 1, aujourd_hui)

    # Date explicite : le 18 novembre [2026].
    if date_detectee is None:
        mois_pattern = '|'.join(MONTHS)
        m = re.search(rf'\b(?:le\s+)?(\d{{1,2}})\s+({mois_pattern})(?:\s+(\d{{4}}))?\b', texte)
        if m:
            jour, mois = int(m.group(1)), MONTHS[m.group(2)]
            annee = int(m.group(3)) if m.group(3) else aujourd_hui.year
            date_detectee = _date_future(jour, mois, annee, aujourd_hui)
            if date_detectee and not m.group(3) and date_detectee < aujourd_hui:
                date_detectee = _date_future(jour, mois, annee + 1, aujourd_hui)

    # Dates relatives : attention, après-demain avant demain.
    if date_detectee is None:
        if re.search(r'\b(apres demain|day after tomorrow)\b', texte):
            date_detectee = aujourd_hui + timedelta(days=2)
        elif re.search(r'\b(demain|tomorrow)\b', texte):
            date_detectee = aujourd_hui + timedelta(days=1)
        elif re.search(r'\b(aujourd hui|today)\b', texte):
            date_detectee = aujourd_hui

    if date_detectee is None:
        for mot, numero in WEEKDAYS.items():
            if re.search(rf'\b{mot}\b', texte):
                decalage = (numero - aujourd_hui.weekday()) % 7
                if re.search(r'\b(next|prochain|prochaine)\b', texte):
                    decalage = decalage or 7
                elif decalage == 0:
                    decalage = 7
                date_detectee = aujourd_hui + timedelta(days=decalage)
                break

    # 9 AM, 2:30 PM.
    m = re.search(r'\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\b', texte)
    if m:
        heure, minute = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) == 'pm' and heure != 12:
            heure += 12
        if m.group(3) == 'am' and heure == 12:
            heure = 0
        heure_detectee = f'{heure:02d}:{minute:02d}'

    # 09h, 9h30, 14:30, 9 heures, 9 heures 30.
    if heure_detectee is None:
        m = re.search(r'\b([01]?\d|2[0-3])\s*(?:h(?:eures?)?|heures?|:)\s*([0-5]?\d)?\b', texte)
        if m:
            heure, minute = int(m.group(1)), int(m.group(2) or 0)
            if re.search(r'\b(du soir|de l apres midi)\b', texte) and 1 <= heure <= 11:
                heure += 12
            elif re.search(r'\b(du matin)\b', texte) and heure == 12:
                heure = 0
            heure_detectee = f'{heure:02d}:{minute:02d}'

    # Heures en toutes lettres : neuf heures, quatorze heures trente.
    if heure_detectee is None:
        mots_nombres = '|'.join(sorted((list(UNITS) + list(TENS)), key=len, reverse=True))
        # Capture le nombre avant "heure(s)" ainsi que les minutes éventuelles.
        m = re.search(rf'\b((?:{mots_nombres})(?:\s+(?:et\s+)?(?:un|une|deux|trois|quatre|cinq|six|sept|huit|neuf))?)\s+heures?\b', texte)
        if m:
            heure = convertir_nombre(m.group(1))
            if heure is not None and 0 <= heure <= 23:
                minute = 0
                suite = texte[m.end():]
                mm = re.match(r'\s+(et\s+quart|et\s+demie|[a-z]+(?:\s+(?:et\s+)?[a-z]+){0,2}|\d{1,2})\b', suite)
                if mm:
                    valeur = mm.group(1)
                    if valeur == 'et quart':
                        minute = 15
                    elif valeur == 'et demie':
                        minute = 30
                    else:
                        trouve = convertir_nombre(valeur)
                        if trouve is not None:
                            minute = trouve
                if re.search(r'\b(du soir|de l apres midi)\b', texte) and 1 <= heure <= 11:
                    heure += 12
                elif re.search(r'\b(du matin)\b', texte) and heure == 12:
                    heure = 0
                heure_detectee = f'{heure:02d}:{minute:02d}'

    return {'date': date_detectee.isoformat() if date_detectee else None,
            'time': heure_detectee}


if __name__ == '__main__':
    reference = datetime(2026, 11, 17, 18, 0, tzinfo=TIMEZONE)
    tests = {
        'C est possible demain à 10 heures du matin.': ('2026-11-18', '10:00'),
        'Je veux celui du 18 novembre à 9 heures.': ('2026-11-18', '09:00'),
        'Demain à neuf heures.': ('2026-11-18', '09:00'),
        'Demain à 15h.': ('2026-11-18', '15:00'),
        'Vendredi à quatorze heures trente.': ('2026-11-20', '14:30'),
        'Le 25/11/2026 à 11h30.': ('2026-11-25', '11:30'),
        'Après-demain à 16h.': ('2026-11-19', '16:00'),
        'Can I come tomorrow at 12 AM?': ('2026-11-18', '00:00'),
        'Can I come tomorrow at 12 PM?': ('2026-11-18', '12:00'),
    }
    print('\n=== EXTRACTION DATE ET HEURE MEDCALL-AI ===')
    for phrase, attendu in tests.items():
        resultat = extraire_date_heure(phrase, maintenant=reference)
        correct = (resultat['date'], resultat['time']) == attendu
        print(('OK' if correct else 'ERREUR'), '|', phrase, '->', resultat)
