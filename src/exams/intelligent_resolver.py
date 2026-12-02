"""WP4 — Résolution prudente des examens MedCall-AI.

À installer dans src/exams/intelligent_resolver.py.
Aucune écriture SQLite ; les propositions sont TOUJOURS à confirmer.
Ollama est facultatif : en son absence, les règles existantes fonctionnent.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites, charger_examens, normaliser
from src.agent.llm_budget import guarded_urlopen

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
# Adapter à un modèle installé localement : `ollama list`.
OLLAMA_MODEL = "llama3.1:8b"


# Corrections strictement bornées à des noms explicites d'examens.
# Ne jamais inférer une modalité à partir du seul mot « examen », de
# symptômes ou d'une région anatomique.
_FAUTES_EXPLICITES = {
    "coroscaner": "coroscanner",
    "uroscaner": "uroscanner",
    "scaner": "scanner",
    "echographi": "echographie",
}

_MODALITE_EXPLICITE = re.compile(
    r"\b(irm|irn|mri|scanner|scaner|tdm|radio|radiographie|"
    r"echographie|echographi|echo|mammographie|doppler|"
    r"coroscanner|coroscaner|uroscanner|uroscaner|"
    r"tomodensitometrie|resonance magnetique)\b"
)


def _corriger_fautes_connues(question: str) -> str:
    """Corrige uniquement un petit dictionnaire auditable de graphies."""
    texte = question
    for faute, forme in _FAUTES_EXPLICITES.items():
        texte = re.sub(rf"(?i)\b{re.escape(faute)}\b", forme, texte)
    # MEDCALL_WP4_NORMALIZATION_V2

    texte = re.sub(
        r"(?i)\bi\s+r\s+m\b",
        "IRM",
        texte
    )

    texte = re.sub(
        r"(?i)\bimagerie par r[eé]sonance magn[eé]tique\b",
        "IRM",
        texte
    )

    texte = re.sub(
        r"(?i)\bradiograhie\b",
        "radiographie",
        texte
    )

    texte = re.sub(
        r"(?i)\btomodensitom[eé]trie\b",
        "scanner",
        texte
    )

    # Le pelvis depend ici de la modalite IRM.
    # Ne pas changer le sens de "bassin" pour les autres examens.

    texte = re.sub(
        r"(?i)\birm\s+(?:du\s+)?pelvis\b",
        "IRM pelvienne",
        texte
    )

    # Garder la specification explicite "en charge".
    # Ne pas transformer une radio generique en examen specialise.

    if re.search(r"(?i)\ben\s+charge\b", texte):
        texte = re.sub(
            r"(?i)\bradio\b",
            "radiographie",
            texte
        )

    return texte


def _cote_explicite(question: str) -> bool:
    """Le modèle ne peut pas ajouter un côté absent des mots du patient."""
    return bool(re.search(
        r"\b(droit|droite|gauche|right|left|bilateral|bilaterale|"
        r"bilateraux|both sides)\b", normaliser(question)
    ))



# MEDCALL_WP4_CANDIDATES_V3

def _selectionner_candidats(question, entites, limite=10):

    from rapidfuzz import fuzz
    from src.exams.matcher import (
        normaliser_modalite,
        normaliser_cote,
        noms_possibles
    )

    texte = normaliser(question)

    modalite = entites.get("modality")
    anatomie = entites.get("anatomy")
    cote = entites.get("laterality")

    # IRN est une confusion explicite autorisee
    # pour la recherche de candidats uniquement.
    if not modalite:
        if re.search(r"\birn\b", texte):
            modalite = "IRM"

    if not modalite:
        return []

    candidats = []

    for examen in charger_examens():

        if (
            normaliser_modalite(examen["modalite"])
            != normaliser_modalite(modalite)
        ):
            continue

        if anatomie and (
            normaliser(examen["region"])
            != normaliser(anatomie)
        ):
            continue

        if cote:
            if (
                normaliser_cote(examen["lateralite"])
                != normaliser_cote(cote)
            ):
                continue

        elif normaliser_cote(
            examen["lateralite"]
        ) not in ("na",):
            continue

        score = max(
            fuzz.token_set_ratio(texte, nom)
            for nom in noms_possibles(examen)
        )

        candidats.append({
            "exam_id": examen["exam_id"],
            "nom_examen": examen["nom_examen"],
            "modalite": examen["modalite"],
            "region": examen["region"],
            "lateralite": examen["lateralite"],
            "score": round(score, 2)
        })

    candidats.sort(
        key=lambda e: e["score"],
        reverse=True
    )

    return candidats[:limite]


def _demander_ollama(question: str, model: str, timeout: float = 12, candidats=None) -> dict | None:
    """Extrait seulement les informations explicitement demandées, en JSON."""
    system = (
        "Tu extrais des informations d'examens d'imagerie, sans poser de diagnostic. "
        "Ne devine JAMAIS un examen à partir de douleurs ou symptômes. "
        "Si le patient n'a pas nommé une modalité ou région suffisamment précisément, "
        "laisse le champ à null. Une faute évidente 'IRN' peut signifier 'IRM' "
        "si le contexte fait clairement référence à un examen. "
        "Réponds EXCLUSIVEMENT par un objet JSON aux clés "
        "modality, anatomy, laterality, sans explication. "
        "modalité parmi IRM, Scanner, Radiographie, Échographie ou null ; "
        "laterality parmi droite, gauche, bilatérale ou null."
    )

    if not candidats:
        return None

    system += (
        " Tu dois travailler exclusivement avec les "
        "candidats fournis dans la liste suivante. "
        "N'invente aucun examen, aucune region et aucun cote. "
        "Ne choisis pas un candidat sur la base de symptomes. "
        "Si la demande ne correspond pas clairement a "
        "un candidat, utilise des valeurs null. "
        "Candidats autorises : "
        + json.dumps(candidats, ensure_ascii=False)
    )

    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question[:1000]},
        ],
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with guarded_urlopen("WP4", req, timeout=timeout) as response:
            data = json.load(response)
        content = data.get("message", {}).get("content", "")
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
        return None


def _valider_suggestion(suggestion: dict, catalog: list[dict]) -> dict:
    """N'accepte que des valeurs normalisables vers le catalogue existant."""
    modalites = {normaliser(e.get("modalite")): e.get("modalite") for e in catalog}
    regions = {normaliser(e.get("region")): e.get("region") for e in catalog}
    alias_modalites = {
        "irm": "irm", "mri": "irm",
        "scanner": "scanner", "tdm": "scanner",
        "radiographie": "radiographie", "radio": "radiographie",
        "echographie": "echographie", "echo": "echographie",
    }
    alias_regions = {
        "knee": "genou", "shoulder": "epaule", "ankle": "cheville",
        "brain": "cerveau", "chest": "thorax", "abdomen": "abdomen",
    }
    modalite = normaliser(suggestion.get("modality"))
    modalite = alias_modalites.get(modalite, modalite)
    region = normaliser(suggestion.get("anatomy"))
    region = alias_regions.get(region, region)
    cote = normaliser(suggestion.get("laterality"))
    cote = {
        "droit": "droite", "right": "droite", "left": "gauche",
        "bilateral": "bilatérale", "bilaterale": "bilatérale",
    }.get(cote, cote)

    return {
        "modality": modalites.get(modalite),
        "anatomy": regions.get(region),
        "laterality": cote if cote in {"droite", "gauche", "bilatérale"} else None,
    }


def resoudre_examen(
    question: str,
    *,
    utiliser_ollama: bool = True,
    modele_ollama: str = OLLAMA_MODEL,
) -> dict[str, Any]:
    """Résout une demande, sans réserver ni confirmer aucun examen.

    Sortie: status, reason, message, candidates, exam éventuel,
    entities, source, llm_called.
    """
    if not isinstance(question, str) or not question.strip():
        return {
            "status": "NEED_CLARIFICATION",
            "reason": "EMPTY_QUESTION",
            "message": "Quel examen souhaitez-vous effectuer ?",
            "candidates": [],
            "entities": {},
            "source": "RULES",
            "llm_called": False,
        }

    # Première passe : graphies connues, sans LLM ni déduction médicale.
    question_corrigee = _corriger_fautes_connues(question)
    entites = extraire_entites(question_corrigee)
    resultat = rechercher_examen_par_entites(entites, question=question_corrigee)

    # Une correspondance unique ou une ambiguïté de latéralité ne doit pas
    # être renégociée par le modèle de langage.
    if resultat.get("status") == "PENDING_CONFIRMATION" or resultat.get("reason") in {
        "LATERALITY_MISSING", "LATERALITY_AMBIGUOUS", "MULTIPLE_MATCHES",
    }:
        return {**resultat, "entities": entites, "source": "RULES", "llm_called": False}

    if not utiliser_ollama:
        return {**resultat, "entities": entites, "source": "RULES", "llm_called": False}

    # Les plaintes/symptômes seuls ne justifient aucune suggestion d'examen.
    # On ne demande au LLM que de reformuler une demande d'imagerie explicite.
    # « Quel examen pour ma douleur ? » NE constitue pas une modalité
    # explicitement demandée. On bloque aussi tout appel au LLM dans ce cas.
    demande_imagerie = bool(_MODALITE_EXPLICITE.search(normaliser(question)))
    if not demande_imagerie:
        return {**resultat, "entities": entites, "source": "RULES", "llm_called": False}


    candidats_autorises = _selectionner_candidats(
        question_corrigee, entites
    )

    if not candidats_autorises:
        return {
            **resultat,
            "entities": entites,
            "source": "RULES",
            "llm_called": False
        }

    suggestion = _demander_ollama(
        question,
        modele_ollama,
        candidats=candidats_autorises
    )
    if not suggestion:
        return {**resultat, "entities": entites, "source": "RULES", "llm_called": True}

    candidats_valides = _valider_suggestion(suggestion, charger_examens())
    # Le LLM ne peut pas modifier les règles, inventer une latéralité absente,
    # ou introduire une modalité sans preuve explicite dans la phrase.
    fusion = {
        "modality": entites.get("modality") or candidats_valides.get("modality"),
        "anatomy": entites.get("anatomy") or candidats_valides.get("anatomy"),
        "laterality": entites.get("laterality") or (
            candidats_valides.get("laterality") if _cote_explicite(question) else None
        ),
    }
    # Autoriser également la date et l'heure déjà extraites.
    fusion.update({k: entites.get(k) for k in ("date", "time")})
    nouveau = rechercher_examen_par_entites(fusion, question=question_corrigee)


    if nouveau.get("status") == "PENDING_CONFIRMATION":

        identifiant = (
            nouveau.get("exam") or {}
        ).get("exam_id")

        ids_autorises = {
            candidat["exam_id"]
            for candidat in candidats_autorises
        }

        if identifiant not in ids_autorises:
            return {
                **resultat,
                "entities": entites,
                "source": "RULES",
                "llm_called": True,
                "llm_rejected": "OUTSIDE_CANDIDATES"
            }

    if nouveau.get("status") == "PENDING_CONFIRMATION":
        return {
            **nouveau, "entities": fusion,
            "source": "RULES_AND_OLLAMA", "llm_called": True,
        }
    # Ne pas dégrader un résultat préexistant ni sélectionner arbitrairement.
    if nouveau.get("status") == "NEED_CLARIFICATION":
        return {
            **nouveau, "entities": fusion,
            "source": "RULES_AND_OLLAMA", "llm_called": True,
        }
    return {**resultat, "entities": entites, "source": "RULES", "llm_called": True}
