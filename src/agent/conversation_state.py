"""WP6 – état explicite des préférences horaires, indépendant du LLM."""
from dataclasses import dataclass, field
import re
import unicodedata


def _norm(s: str) -> str:
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return ' '.join(''.join(c for c in s if not unicodedata.combining(c)).split())


@dataclass
class CalendarPreferences:
    periode: str | None = None
    apres: str | None = None
    avant: str | None = None
    date: str | None = None
    excluded_weekdays: set[int] = field(default_factory=set)
    week_scope: str | None = None  # REMAINING_WEEK ou NEXT_WEEK

    def update(self, texte: str) -> None:
        t = _norm(texte)
        if re.search(r'\b(?:apres midi|apres-midi)\b', t):
            self.periode = 'APRES_MIDI'
            self.apres = self.avant = None
        elif re.search(r'\bmatin\b', t):
            self.periode = 'MATIN'
            self.apres = self.avant = None
        # Ne pas interpréter une heure isolée comme une préférence.
        m = re.search(r'\b(?:pas avant|a partir de|apres)\s+(\d{1,2})\s*(?:h|heures?)(?:\s*(\d{1,2}))?', t)
        if m and int(m[1]) <= 23 and int(m[2] or 0) <= 59:
            self.apres = f'{int(m[1]):02d}:{int(m[2] or 0):02d}'
        m = re.search(r'(?<!pas )\b(?:avant|pas apres)\s+(\d{1,2})\s*(?:h|heures?)(?:\s*(\d{1,2}))?', t)
        if m and int(m[1]) <= 23 and int(m[2] or 0) <= 59:
            self.avant = f'{int(m[1]):02d}:{int(m[2] or 0):02d}'
        # Préférences négatives : exclusion explicite sans déduire une date.
        jours = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
                 "vendredi": 4, "samedi": 5, "dimanche": 6}
        for mot, numero in jours.items():
            exclusion = rf"\b(?:sauf|excepte|hormis|pas|eviter|exclure)\s+(?:le\s+)?{mot}\b"
            if re.search(exclusion, t) or re.search(rf"\b(?:indisponible|pas disponible)\s+(?:le\s+)?{mot}\b", t):
                self.excluded_weekdays.add(numero)
            elif re.search(rf"\b(?:finalement|aussi)\s+(?:le\s+)?{mot}\s+(?:me convient|est possible)\b", t):
                self.excluded_weekdays.discard(numero)
        # MEDCALL_WP5_WP6_FINAL_FIX_20261119
        # Groupes : « sauf lundi et samedi », « sauf lundi, mardi et samedi ».
        # Ne pas inventer des exclusions sans mot négatif explicite.
        _jour_pat = r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
        _group = re.search(
            rf"\b(?:sauf|excepte|hormis|eviter|exclure|pas)\s+(?:le\s+)?"
            rf"({_jour_pat}(?:\s*(?:,|et|ou)\s*(?:le\s+)?{_jour_pat})+)", t
        )
        if _group:
            for _name in re.findall(_jour_pat, _group.group(1)):
                self.excluded_weekdays.add(jours[_name])
        if re.search(r"\b(?:reste de la semaine|ce qui reste de la semaine|cette semaine|dans la semaine)\b", t):
            self.week_scope = "REMAINING_WEEK"
            self.date = None
        elif re.search(r"\b(?:semaine prochaine|la semaine prochaine)\b", t):
            self.week_scope = "NEXT_WEEK"
            self.date = None
        # Date analysée par le module de dates déjà validé dans BookingDialogue.
        # Import paresseux pour éviter un chargement circulaire.
        if not self.week_scope and re.search(r'\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|demain|\d{1,2}/\d{1,2})\b', t):
            from src.agent.booking_dialogue import _date_preferee
            candidate = _date_preferee(texte)
            if candidate:
                self.date = candidate

    @property
    def active(self) -> bool:
        return bool(self.periode or self.apres or self.avant or self.excluded_weekdays or self.week_scope)
