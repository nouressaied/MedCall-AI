"""Raccordement prudent du secours WP4 au dialogue de réservation.

Ne tente jamais une réservation. Ne transforme que deux graphies explicites
connues, après validation par le résolveur WP4. Maximum 1 appel LLM ici.
"""
from __future__ import annotations
import re
from typing import Callable

# Graphies fréquemment mal transcrites, pour lesquelles le résolveur peut
# confirmer la modalité. Les examens spéciaux sont gérés par le gazetteer WP4.
_REPARATIONS = (
    (re.compile(r"(?<!\w)irn(?!\w)", re.I), "IRM", "irm"),
    (re.compile(r"(?<!\w)échographi(?!\w)", re.I), "échographie", "echographie"),
)


def repondre_avec_secours_wp4(dialogue, texte: str,
                              resolver: Callable | None = None):
    """Retourne (réponse BookingDialogue, nombre réel d'appels WP4).

    Pas d'appel si la phrase ne contient aucune graphie à réparer.
    Le LLM ne peut jamais remplacer des mots comme « droite » ou « gauche ».
    Le texte corrigé préserve date, heure, contexte, et identité du patient.
    """
    trouvés = [(pattern, remplacement, modalite) for pattern, remplacement, modalite
               in _REPARATIONS if pattern.search(texte or "")]
    if len(trouvés) != 1:
        return dialogue.repondre(texte), 0

    if resolver is None:
        from src.exams.intelligent_resolver import resoudre_examen
        resolver = resoudre_examen
    resolution = resolver(texte, utiliser_ollama=True)
    appels = int(bool(resolution.get("llm_called", False)))
    entites = resolution.get("entities") or {}
    modalite_llm = str(entites.get("modality") or "").casefold()
    # Le candidat identifié ne suffit pas : seule une modalité validée par
    # le résolveur WP4 autorise à corriger la graphie explicitement présente.
    pattern, remplacement, modalite_requise = trouvés[0]
    import unicodedata
    normalise = "".join(c for c in unicodedata.normalize("NFD", modalite_llm)
                        if unicodedata.category(c) != "Mn")
    if normalise != modalite_requise:
        return dialogue.repondre(texte), appels
    corrige = pattern.sub(remplacement, texte)
    print("[WP4 SECOURS RESERVATION]", remplacement, "|", resolution.get("source"),
          "| LLM:", appels)
    return dialogue.repondre(corrige), appels
