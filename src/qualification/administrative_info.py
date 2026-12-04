
import csv
import re
import unicodedata

from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.storage.center_closures import consulter_ouverture_centre
from src.qualification.french_dates import extraire_date_explicite

TZ = ZoneInfo("Africa/Tunis")

CATALOGUE = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "catalogue_examens.csv"
)


def normaliser(texte):
    texte = unicodedata.normalize(
        "NFD", str(texte or "").lower()
    )
    texte = "".join(
        c for c in texte
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(
        re.sub(r"[^\w\s]", " ", texte).split()
    )


def qualifier_administratif(texte):

    t = normaliser(texte)

    # Ne pas intercepter une question composee.
    if len(re.findall(r"[?;]", texte)) > 1:
        return None

    if re.search(
        r"\bet\s+(?:quels?|quelles?|comment|"
        r"combien|est ce|pouvez|acceptez|"
        r"a quelle|a quel|ou)\b", t
    ):
        return None

    # Ne pas confondre avec une demande de reservation.
    if re.search(
        r"\b(?:reserv\w*|annul\w*|modifi\w*|"
        r"rdv|rendez vous|medecins?|docteurs?|"
        r"radiologues?|irm|scanner|radiographie|"
        r"echographie)\b", t
    ):
        return None

    if re.search(
        r"\b(?:combien d examens|"
        r"combien de types d examens|"
        r"nombre d examens|"
        r"combien d types d examens)\b", t
    ):
        return "CATALOGUE_COUNT"

    centre = bool(re.search(
        r"\b(?:centre|clinique|vous|accueil|"
        r"secretariat|vos horaires)\b", t
    ))

    ouverture = bool(re.search(
        r"\b(?:ouvert\w*|ferme\w*|"
        r"ouverture|fermeture|"
        r"travaillez|horaires?)\b", t
    ))

    if centre and ouverture:
        return "CENTER_OPENING"

    return None


def extraire_date_administrative(texte):

    # MEDCALL_ADMIN_DATE_FIX_V1
    maintenant = datetime.now(TZ)
    aujourd_hui = maintenant.date()

    date = extraire_date_explicite(
        texte, maintenant
    )

    if date:
        return date

    t = normaliser(texte)

    if "apres demain" in t:
        return (
            aujourd_hui + timedelta(days=2)
        ).isoformat()

    if "demain" in t:
        return (
            aujourd_hui + timedelta(days=1)
        ).isoformat()

    if "aujourd hui" in t:
        return aujourd_hui.isoformat()

    jours = [
        "lundi", "mardi", "mercredi",
        "jeudi", "vendredi", "samedi",
        "dimanche"
    ]

    for index, jour in enumerate(jours):

        if re.search(r"\b" + jour + r"\b", t):

            delta = (
                index - aujourd_hui.weekday()
            ) % 7

            if delta == 0 and "prochain" in t:
                delta = 7

            return (
                aujourd_hui + timedelta(days=delta)
            ).isoformat()

    return None


def repondre_administratif(texte):

    intention = qualifier_administratif(texte)

    if intention == "CATALOGUE_COUNT":

        with CATALOGUE.open(
            encoding="utf-8-sig",
            newline=""
        ) as fichier:

            total = sum(
                1 for _ in csv.DictReader(fichier)
            )

        return {
            "status": "SUCCESS",
            "intent": intention,
            "answer": (
                f"Notre catalogue contient {total} examens. "
                "Leur disponibilite depend du calendrier "
                "et des ressources du centre."
            )
        }

    if intention != "CENTER_OPENING":
        return None

    date = extraire_date_administrative(texte)

    if date == "INVALID_DATE":
        return {
            "status": "INVALID_DATE",
            "intent": intention,
            "answer": (
                "La date indiquee est invalide. "
                "Pouvez-vous la preciser ?"
            )
        }

    if not date:
        return None

    # Une question portant sur une heure precise
    # sera conservee pour le parcours existant.
    if re.search(
        r"\b\d{1,2}\s*(?:h|heures?)\b|\d{1,2}:\d{2}",
        texte.lower()
    ):
        return None

    result = consulter_ouverture_centre(date)
    from src.agent.conversation_v3 import DAYS
    d = datetime.fromisoformat(date).date()
    mois = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
    date_lisible = f"{DAYS[d.weekday()]} {d.day} {mois[d.month - 1]} {d.year}"
    def heure_lisible(value):
        h, m = value.split(":")
        return f"{int(h)} h" + (f" {m}" if m != "00" else "")

    if result["status"] == "CENTER_CLOSED":
        answer = (
            f"Notre centre est fermé le {date_lisible}. "
            f"Motif : {result['reason']}."
        )

    elif result["status"] == "CENTER_OPEN":
        answer = (
            f"Notre centre est ouvert le {date_lisible}, "
            f"de {heure_lisible(result['opening_time'])} "
            f"à {heure_lisible(result['closing_time'])}."
        )

    else:
        answer = "Veuillez preciser la date souhaitee."

    return {
        "status": result["status"],
        "intent": intention,
        "answer": answer,
        "details": result
    }
