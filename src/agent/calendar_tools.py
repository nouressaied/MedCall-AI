"""WP6 – outil calendrier à résultats vérifiés, sans réservation.

Utilise exclusivement les créneaux retournés par availability.py, qui valide
les équipements, salles, médecins et réservations existantes. La génération
automatique de calendrier de ce module historique peut créer des *slots*, mais
ce module ne crée, ne modifie ni n'annule aucun rendez-vous.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.storage.availability import rechercher_creneaux_par_date

TZ = ZoneInfo("Africa/Tunis")


def chercher_creneaux(exam_id: str, *, date: str | None = None,
                      periode: str | None = None, apres: str | None = None,
                      avant: str | None = None, jours: int = 14,
                      limite: int = 3, excluded_weekdays=None,
                      week_scope: str | None = None, excluded_slot_ids=None) -> dict:
    """Filtre des disponibilités réelles; les identifiants restent côté serveur.

    `apres` et `avant` utilisent HH:MM, bornes incluses. Un filtre est appliqué
    AVANT la limite de présentation, pour ne pas perdre des options pertinentes.
    """
    if not isinstance(exam_id, str) or not exam_id.startswith('EX'):
        return {"status": "INVALID_EXAM", "slots": []}
    if week_scope not in (None, 'REMAINING_WEEK', 'NEXT_WEEK'):
        return {"status": "INVALID_WEEK_SCOPE", "slots": []}
    try:
        exclusions = set(excluded_weekdays or ())
        if not exclusions.issubset(set(range(7))):
            raise ValueError("weekday")
    except (TypeError, ValueError):
        return {"status": "INVALID_EXCLUSIONS", "slots": []}
    if periode not in (None, 'MATIN', 'APRES_MIDI'):
        return {"status": "INVALID_PERIOD", "slots": []}
    try:
        limite = max(1, min(int(limite), 10))
        jours = max(1, min(int(jours), 30))
        for h in (apres, avant):
            if h is not None:
                datetime.strptime(h, '%H:%M')
        if date:
            debut = datetime.strptime(date, '%Y-%m-%d').date()
        else:
            debut = datetime.now(TZ).date()
    except (ValueError, TypeError):
        return {"status": "INVALID_FILTER", "slots": []}
    if date and debut < datetime.now(TZ).date():
        return {"status": "PAST_DATE", "slots": []}
    if week_scope == 'REMAINING_WEEK' and not date:
        jours = 7 - debut.weekday()
    elif week_scope == 'NEXT_WEEK' and not date:
        debut += timedelta(days=7 - debut.weekday())
        jours = 7
    jours_cibles = 1 if date else jours
    rejected_slots = {str(slot_id) for slot_id in (excluded_slot_ids or ())}
    selection = []
    for offset in range(jours_cibles):
        jour_date = debut + timedelta(days=offset)
        if jour_date.weekday() in exclusions:
            continue
        jour = jour_date.isoformat()
        # La recherche source vérifie déjà les ressources. On filtre *avant*
        # de réduire à `limite`; 5000 couvre le calendrier de démonstration.
        disponibles = rechercher_creneaux_par_date(exam_id, jour, limite=5000)
        for c in disponibles:
            if str(c.get('slot_id')) in rejected_slots:
                continue
            heure = str(c['slot_time'])[:5]
            if periode == 'MATIN' and heure >= '12:00':
                continue
            if periode == 'APRES_MIDI' and heure < '12:00':
                continue
            if apres is not None and heure < apres:
                continue
            if avant is not None and heure > avant:
                continue
            selection.append(dict(c))
            if len(selection) >= limite:
                return {"status": "SLOTS_FOUND", "slots": selection,
                        "count": len(selection), "exam_id": exam_id}
    return {"status": "SLOTS_FOUND" if selection else "NO_SLOTS",
            "slots": selection, "count": len(selection), "exam_id": exam_id}
