
"""Propositions futures : incluent seulement les créneaux et ressources libres."""
from datetime import datetime
from zoneinfo import ZoneInfo

from src.storage.availability import (
    rechercher_creneaux,
    rechercher_creneaux_par_date
)

TZ = ZoneInfo('Africa/Tunis')


def maintenant_local():
    return datetime.now(TZ)


def lister_creneaux(
    exam_id,
    date_min=None,
    date_exacte=None,
    limite=3,
    exclure=None
):
    try:
        limite = max(1, min(int(limite), 10000))
    except (TypeError, ValueError):
        return []

    candidats = (
        rechercher_creneaux_par_date(
            exam_id,
            date_exacte,
            limite=10000
        )
        if date_exacte
        else rechercher_creneaux(
            exam_id,
            limite=10000,
            date_min=date_min
        )
    )

    valides = []

    for slot in candidats:
        if date_min and slot['slot_date'] < date_min:
            continue

        if date_exacte and slot['slot_date'] != date_exacte:
            continue

        if exclure and (
            slot['slot_date'],
            slot['slot_time']
        ) == exclure:
            continue

        valides.append(slot)

        if len(valides) >= limite:
            break

    return valides


def prochaines_propositions(
    exam_id,
    date_voulue=None,
    heure_refusee=None,
    limite=3
):
    aujourd_hui = maintenant_local().date().isoformat()
    date_min = max(
        date_voulue or aujourd_hui,
        aujourd_hui
    )

    exclure = (
        (date_voulue, heure_refusee)
        if date_voulue and heure_refusee
        else None
    )

    if date_voulue and date_voulue >= aujourd_hui:
        meme_jour = lister_creneaux(
            exam_id,
            date_min=date_voulue,
            date_exacte=date_voulue,
            limite=limite,
            exclure=exclure
        )

        if meme_jour:
            return meme_jour, 'SAME_DAY'

    suivants = lister_creneaux(
        exam_id,
        date_min=date_min,
        limite=10000,
        exclure=exclure
    )

    if date_voulue and date_voulue >= aujourd_hui:
        suivants = [
            s for s in suivants
            if s['slot_date'] > date_voulue
        ]

    return suivants[:limite], 'NEXT_DAYS'
