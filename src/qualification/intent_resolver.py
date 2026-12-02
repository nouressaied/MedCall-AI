
"""
MedCall-AI — Résolution hybride des intentions.

Combine :
1. La prédiction sémantique de XLM-RoBERTa.
2. Des règles contextuelles précises.
3. La détection de prédictions incertaines.

Les règles ne modifient ni les rendez-vous
ni les données du patient.
"""

import re
from src.qualification.documentary_rules import demande_documentaire_simple


# Questions administratives clairement identifiables.
ADMIN_PATTERNS = [
    r"\bpay(?:ment|ing)?\b",
    r"\bcash\b",
    r"\bcredit cards?\b",
    r"\bbank cards?\b",
    r"\bdebit cards?\b",
    r"\bpayment methods?\b",
    r"\binvoices?\b",
    r"\breceipts?\b",
    r"\bbilling\b",
    r"\bsettle the bill\b",
    r"\binsurance claims?\b",

    r"\bwheelchair\b",
    r"\baccessible\b",
    r"\baccessibility\b",
    r"\bwaiting (?:room|area)\b",
    r"\bparking\b",

    r"\b(?:reception|front desk)\b",
    r"\bopening hours?\b",
    r"\bclosing hours?\b",
    r"\bcontact details?\b",
    r"\bphone number\b",

    r"\bwhere\b.{0,70}\blocated\b",
    r"\bwhere\b.{0,70}\b(?:center|centre|clinic)\b",
    r"\baddress\b",
]


# Une action explicite de réservation prime sur
# une mention secondaire de paiement.
BOOKING_PATTERNS = [
    r"^\s*(?:please\s+)?(?:book|reserve|schedule|arrange)\b",
    r"\b(?:please|can you|could you|would you)\b"
    r".{0,70}\b(?:book|reserve|schedule|arrange|register)\b",
    r"\b(?:i want to|i'd like to|i would like to)\b"
    r".{0,70}\b(?:book|reserve|schedule|arrange)\b",
    r"\bgo ahead and\b.{0,70}"
    r"\b(?:book|reserve|schedule)\b",
]


# Une mention explicite de créneau disponible
# n'est pas un horaire d'ouverture du centre.
SLOT_PATTERNS = [
    r"\bavailable (?:appointment|time|slot)",
    r"\bappointment availability\b",
    r"\bfree (?:appointment|time|slot)",
    r"\bvacant (?:appointment|time|slot)",
    r"\b(?:appointment|exam|scan|mri|ultrasound)"
    r".{0,45}\b(?:slot|availability)\b",
    r"\b(?:slot|availability)\b"
    r".{0,45}\b(?:appointment|exam|scan|mri|ultrasound)\b",
]



# Vérification explicite d'un planning ou de créneaux.
AVAILABILITY_CHECK_PATTERNS = [
    r"\b(?:check|verify|look up)\b.{0,100}"
    r"\b(?:schedule|calendar|availability|slots?|free times)\b",
]



def correspond(texte, patterns):
    return any(
        re.search(pattern, texte, flags=re.IGNORECASE)
        for pattern in patterns
    )


def resoudre_intention(
    texte_anglais,
    resultat_modele,
):
    """
    Parameters
    ----------
    texte_anglais : str
        Texte déjà traduit en anglais.
    resultat_modele : dict
        Sortie de classifier_intention :
        {intent, score, scores}

    Returns
    -------
    dict
        Intention finale et traçabilité de la décision.
    """

    texte = " ".join(
        texte_anglais.strip().lower().split()
    )

    intention_modele = resultat_modele["intent"]
    score_modele = float(
        resultat_modele["score"]
    )

    scores = resultat_modele.get("scores", {})

    intention_finale = intention_modele
    decision = "XLM_ROBERTA"
    regle = None

    # Priorité 1 : action claire de réservation.
    reservation_explicite = correspond(
        texte, BOOKING_PATTERNS
    )

    # Priorité 2 : demande explicite de créneaux.
    demande_creneau = correspond(
        texte, SLOT_PATTERNS
    )


    verification_planning = correspond(
        texte,
        AVAILABILITY_CHECK_PATTERNS
    )

    demande_reservation_claire = bool(
        re.search(
            r"\b(?:book|reserve|register)\b"
            r"|\bschedule an appointment\b"
            r"|\bmake an appointment\b",
            texte
        )
    )


    # Priorité 3 : question administrative.
    sujet_administratif = correspond(
        texte, ADMIN_PATTERNS
    )

    
    if (
        verification_planning
        and not demande_reservation_claire
    ):
        intention_finale = "CHECK_AVAILABILITY"
        decision = "CONTEXT_RULE"
        regle = "EXPLICIT_AVAILABILITY_CHECK"

    elif reservation_explicite:
        intention_finale = "BOOK_APPOINTMENT"
        decision = "CONTEXT_RULE"
        regle = "EXPLICIT_BOOKING"

    # MEDCALL_WP3_DOCUMENT_RESOLVER_V1
    elif demande_documentaire_simple(texte):
        intention_finale = "GENERAL_INFO"
        decision = "CONTEXT_RULE"
        regle = "ADMIN_DOCUMENTARY_QUESTION"

    elif sujet_administratif and not demande_creneau:
        intention_finale = "GENERAL_INFO"
        decision = "CONTEXT_RULE"
        regle = "ADMINISTRATIVE_QUESTION"


    # Les autres demandes conservent la
    # prédiction du modèle neuronal.

    # Signal indicatif d'incertitude.
    # Ces valeurs sont provisoires et devront
    # être évaluées sur des données annotées.
    faible_confiance = score_modele < 0.60

    ecart_faible = False

    if isinstance(scores, dict) and len(scores) >= 2:
        valeurs = sorted(
            [float(v) for v in scores.values()],
            reverse=True
        )

        ecart_faible = (
            valeurs[0] - valeurs[1] < 0.12
        )

    clarification_recommandee = (
        decision == "XLM_ROBERTA"
        and (faible_confiance or ecart_faible)
    )

    return {
        "intent": intention_finale,
        "score": score_modele,
        "scores": scores,
        "model_intent": intention_modele,
        "decision": decision,
        "rule": regle,
        "clarification_recommandee":
            clarification_recommandee,
    }
