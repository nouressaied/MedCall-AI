
import re
import unicodedata


# ============================================================
# MEDCALL-AI
# QUALIFICATION PRINCIPALE DES DEMANDES - WP3
# ============================================================


# ============================================================
# 1. NORMALISATION DU TEXTE
# ============================================================

def normaliser_texte(texte):
    """
    Normalise une phrase :
    - minuscules
    - suppression des accents
    - suppression de la ponctuation
    - suppression des espaces multiples
    """

    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    texte = re.sub(r"[^\w\s]", " ", texte)

    return " ".join(texte.split())


# ============================================================
# 2. RENDEZ-VOUS EXISTANTS
# ============================================================

EXISTING_APPOINTMENT_PATTERNS = [
    r"\bannulez\s+(?:mon|le)\s+(?:rendez vous|rdv|reservation)\b",
    r"\b(?:mon|le|la) (?:numero|reference) (?:de reservation|de rendez vous|du rendez vous) (?:est |c est )?\d+\b",
    # Existing appointment followed by an anaphoric action.
    r"\b(?:j ai|j avais|je possede) (?:deja )?(?:un|une|mon|ma) (?:rendez vous|rdv|reservation)\b"
    r".{0,100}\b(?:deplacer|recaler|decaler|reporter|modifier|changer|reprogrammer|annuler|consulter|retrouver)\b",
    r"\b(?:mon|ma|le|la) (?:rendez vous|rdv|reservation)\b.{0,80}\b(?:recaler)\b",
    # Examen déja planifié : une demande de déplacement concerne le RDV existant.
    r"\b(?:reporter|decaler|deplacer|reprogrammer|avancer|modifier|changer)\b"
    r".{0,100}\b(?:mon|ma|mes|un|une)\s+"
    r"(?:irm|scanner|radio|radiographie|echographie|mammographie|doppler)\b"
    r".{0,100}\b(?:prevu|programmee?|fixee?|demain|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b",
    # Impossibilité de venir à un examen planifié, même sans le mot rendez-vous.
    r"\b(?:ne\s+)?(?:peux|pourrai|pourrais)\s+pas\s+venir\b"
    r".{0,100}\b(?:mon|ma|mes|un|une)\s+"
    r"(?:irm|scanner|radio|radiographie|echographie|mammographie|doppler)\b",

    # Formulations indirectes : rendez-vous déjà pris ou examen programmé.
    r"\b(?:reporter|decaler|deplacer|reprogrammer|avancer|modifier)\b"
    r".{0,100}\b(?:mon|ma|mes|l)\s*(?:examen|consultation|visite)\b"
    r".{0,80}\b(?:prevu|programmee?|fixee?|demain|vendredi|lundi|mardi|mercredi|jeudi|samedi)?\b",

    # Inversion de l'ordre : « mon examen prévu ... je dois le reporter ».
    r"\b(?:mon|ma|mes)\s+(?:examen|rendez vous|rdv|reservation)\b"
    r".{0,100}\b(?:reporter|decaler|deplacer|reprogrammer|modifier)\b",

    # « Mon rendez-vous a été annulé, je souhaite une explication. »
    r"\b(?:mon|ma|mes)\s+(?:rendez vous|rdv|reservation)\b"
    r".{0,80}\b(?:a ete|est|etait)\s+(?:deja\s+)?(?:annule|supprime|deplace|reporte)\b",

    # « Je ne pourrai pas venir à mon rendez-vous vendredi. »
    r"\b(?:ne\s+)?(?:pourrai|peux|pourrais)\s+pas\s+venir\b"
    r".{0,100}\b(?:rendez vous|rdv|reservation|examen)\b",
    r"\b(?:absent|absence|emp[eê]che|indisponible)\b"
    r".{0,90}\b(?:mon|ma|mes)\s+(?:rendez vous|rdv|examen)\b",

    # Annuler, modifier, déplacer ou confirmer un RDV
    r"\b(?:annuler|supprimer|deplacer|reporter|modifier|"
    r"changer|reprogrammer|decaler|avancer|confirmer)\b"
    r".{0,90}\b(?:mon|ma|mes|le|un)\s+"
    r"(?:rendez vous|rdv|reservation)\b",

    # Exemple : mon rendez-vous, je veux le déplacer
    r"\b(?:mon|ma|mes)\s+"
    r"(?:rendez vous|rdv|reservation)\b"
    r".{0,90}\b(?:annuler|supprimer|deplacer|reporter|"
    r"modifier|changer|reprogrammer|decaler|avancer)\b",

    # Retrouver ou consulter un rendez-vous
    r"\b(?:retrouver|consulter|verifier|connaitre)\b"
    r".{0,90}\b(?:mon|ma|mes)\s+"
    r"(?:rendez vous|rdv|reservation)\b",

    # Date ou heure d'un rendez-vous existant
    r"\b(?:quand|quelle date|quelle heure|"
    r"a quelle heure)\b"
    r".{0,90}\b(?:mon|ma|mes)\s+"
    r"(?:rendez vous|rdv)\b",

    # Patient ayant déjà un rendez-vous
    r"\b(?:j ai deja|j avais|je possede)\b"
    r".{0,90}\b(?:rendez vous|rdv|reservation)\b",

    # Anglais : annulation ou modification
    r"\b(?:cancel|reschedule|change|modify|move|check)\b"
    r".{0,90}\b(?:my|existing)\s+appointment\b",

    r"\bmy appointment\b"
    r".{0,90}\b(?:cancel|reschedule|change|modify|move)\b",
]


# ============================================================
# 3. NOUVEAUX RENDEZ-VOUS
# ============================================================

NEW_APPOINTMENT_PATTERNS = [

    # Réservation explicite
    r"\b(?:prendre|fixer|reserver|obtenir|"
    r"planifier|programmer)\b"
    r".{0,90}\b(?:rendez vous|rdv|creneau|examen|"
    r"irm|scanner|radiographie|echographie)\b",

    # Expression d'une demande de nouveau RDV
    r"\b(?:je voudrais|je souhaite|je veux)\b"
    r".{0,90}\b(?:un rendez vous|un rdv|"
    r"une reservation)\b",

    # Recherche de créneaux disponibles
    # Correction du test 06/24
    r"\b(?:chercher|cherche|rechercher|trouver|"
    r"avoir|obtenir)\b"
    r".{0,90}\b(?:creneau|creneaux|"
    r"disponibilite|disponibilites)\b"
    r".{0,90}\b(?:irm|scanner|radiographie|"
    r"echographie|examen)\b",

    # Disponibilité d'un examen
    r"\b(?:disponibilite|disponibilites|"
    r"disponible|creneaux|horaires disponibles)\b"
    r".{0,90}\b(?:irm|scanner|radiographie|"
    r"echographie|examen)\b",

    # Variantes de recherche de disponibilités
    r"\b(?:y a t il|avez vous|est ce qu il y a)\b"
    r".{0,90}\b(?:creneau|creneaux|"
    r"disponibilite|disponible)\b",

    # Anglais : réservation
    r"\b(?:book|schedule|make)\b"
    r".{0,90}\b(?:appointment|mri|scan|ultrasound)\b",

    # Anglais : recherche de créneaux
    r"\b(?:find|check|look for)\b"
    r".{0,90}\b(?:available slots|availability|"
    r"appointment slots)\b",
]


# ============================================================
# 4. INFORMATIONS GENERALES ET EXAMENS
# ============================================================

GENERAL_INFORMATION_PATTERNS = [

    # Informations administratives
    r"\b(?:horaires d ouverture|heures d ouverture|"
    r"adresse du centre|ou se trouve|localisation|"
    r"tarifs|prix|paiement|facture|parking|"
    r"accessibilite)\b",

    # Informations sur les examens
    r"\b(?:comment se deroule|comment se passe|"
    r"preparation pour|faut il etre a jeun)\b",

    # Informations en anglais
    r"\b(?:opening hours|address|location|"
    r"payment methods|invoice|parking)\b",
]


# ============================================================
# WP3 : GARDE-FOU HORS PERIMETRE
# ============================================================

# Signaux négatifs suffisamment explicites. Le vocabulaire n'est pas une
# liste exhaustive : en cas d'ambiguïté, on n'invente pas un examen.
HORS_PERIMETRE_MOTIFS = (
    # D'autres métiers ou services médicaux ne sont pas une réservation d'imagerie.
    r"\b(?:dentiste|dentaire|orthodontiste|coiffeur|veterinaire|veto|psychologue|"
    r"pharmacie|pharmacien|medicaments?|ordonnance|hopital|clinique)\b",
    r"\b(?:compte bancaire|carte de credit personnelle|banque|assurance auto)\b",
    r"\b(?:pizza|pizzeria|restaurant|resto|gateau|chocolat|recette|cuisine|cuisiner)\b",
    r"\b(?:spa|massage|coiffeur|coiffure|salon de beaute|manucure)\b",
    r"\b(?:billet d avion|avion|vol pour|aeroport|hotel|chambre d hotel|taxi|uber)\b",
    r"\b(?:cinema|concert|theatre|ordinateur|portable|telephone portable)\b",
    r"\b(?:acheter un billet|commander a manger|reserver une table)\b",
)

# N'empêche pas l'utilisateur de poser une question médicale pourtant
# contenant un mot étranger (exemple : IRM après accident de taxi).
ANCRAGE_MEDICAL_FORT = re.compile(
    r"\b(?:irm|irn|mri|scanner|radiographie|radiologie|radiologue|"
    r"echographie|mammographie|doppler|osteodensitometrie|imagerie|"
    r"examen medical|centre d imagerie|centre medical)\b"
)


def demande_hors_perimetre(texte):
    """Détecte les demandes manifestement étrangères au centre d'imagerie."""
    t = normaliser_texte(texte)
    if ANCRAGE_MEDICAL_FORT.search(t):
        return False
    return any(re.search(motif, t) for motif in HORS_PERIMETRE_MOTIFS)


# ============================================================
# 5. CONSTRUCTION DU RESULTAT
# ============================================================

def construire_resultat(
    route,
    reason,
    intention_detaillee=None,
):
    """
    Retourne un résultat homogène pour app.py.
    """

    return {
        "route": route,
        "reason": reason,
        "detailed_intent": intention_detaillee,
    }


# ============================================================
# 6. QUALIFICATION PRINCIPALE
# ============================================================

def qualifier_demande(
    texte,
    intention_detaillee=None,
):
    """
    Identifie la branche principale du dialogue.

    Routes possibles :
        NEW_APPOINTMENT
        EXISTING_APPOINTMENT
        GENERAL_INFORMATION
        HUMAN_TRANSFER

    La fonction ne réalise aucune modification
    dans la base de données SQLite.
    """

    texte_norm = normaliser_texte(texte)

    # --------------------------------------------------------
    # 1. Demande vide
    # --------------------------------------------------------

    if not texte_norm:
        return construire_resultat(
            route="HUMAN_TRANSFER",
            reason="EMPTY_REQUEST",
            intention_detaillee=intention_detaillee,
        )

    # WP3 : exclusion explicite de demandes étrangères au domaine médical.
    # Prioritaire sur « prendre rendez-vous » et sur le repli du classifieur.
    # Une confidence XLM-R forte ne garantit pas l'appartenance au domaine.
    if demande_hors_perimetre(texte_norm):
        return construire_resultat(
            route="HUMAN_TRANSFER",
            reason="OUT_OF_SCOPE_RULE",
            intention_detaillee=intention_detaillee,
        )

    # Les demandes documentaires, même composées, restent informatives.
    # Important : une véritable réservation ou une demande de créneau conserve
    # la priorité du parcours de rendez-vous. Le mot "scanner" seul n'est pas
    # une demande de disponibilité.
    # MEDCALL_WP3_DOCUMENT_ROUTER_V1
    from src.qualification.documentary_rules import demande_documentaire_simple

    if demande_documentaire_simple(texte):
        return construire_resultat(
            route="GENERAL_INFORMATION",
            reason="ADMIN_DOCUMENTARY_QUESTION",
            intention_detaillee="GENERAL_INFO",
        )

    demande_reservation_explicite = bool(re.search(
        r"\b(?:reserver|reservation|prendre|fixer|programmer|planifier|"
        r"rendez vous|rdv|creneaux?|disponibilites?|disponible|"
        r"puis je venir|puis je passer|je peux venir)\b", texte_norm
    ))
    question_documentaire = bool(re.search(
        r"\b(?:quels? documents?|quelles? pieces?|quoi apporter|a apporter|"
        r"faut il apporter|documents? necessaires?|documents? a fournir|"
        r"comment se deroule|comment se passe|preparation|"
        r"faut il etre a jeun|combien de temps|duree|"
        r"horaires? (?:du centre|d ouverture|de la clinique|du docteur|du medecin)|"
        r"horaires? de (?:dr|docteur|medecin)|"
        r"quels? sont (?:vos|les) horaires?)\b", texte_norm
    ))
    if question_documentaire and not demande_reservation_explicite:
        return construire_resultat(
            route="GENERAL_INFORMATION",
            reason="DOCUMENTARY_QUESTION_RULE",
            intention_detaillee=intention_detaillee,
        )

    # --------------------------------------------------------
    # 2. Rendez-vous existant
    # Priorité pour éviter de créer un nouveau rendez-vous
    # --------------------------------------------------------

    for pattern in EXISTING_APPOINTMENT_PATTERNS:

        if re.search(pattern, texte_norm):

            return construire_resultat(
                route="EXISTING_APPOINTMENT",
                reason="EXISTING_APPOINTMENT_RULE",
                intention_detaillee=intention_detaillee,
            )

    # --------------------------------------------------------
    # 3. Nouveau rendez-vous
    # --------------------------------------------------------


    # MEDCALL_DOCTOR_COLLECTIVE_ROUTING_V1
    if (
        re.search(r"\b(?:medecins|docteurs|radiologues)\b", texte_norm)
        and re.search(r"\b(?:disponib\w*|libres?|travaille\w*)\b", texte_norm)
        and not re.search(
            r"\b(?:reserv\w*|rendez vous|rdv|annul\w*|modifi\w*)\b",
            texte_norm
        )
    ):
        return construire_resultat(
            route="GENERAL_INFORMATION",
            reason="DOCTOR_COLLECTIVE_AVAILABILITY",
            intention_detaillee=intention_detaillee
        )

    for pattern in NEW_APPOINTMENT_PATTERNS:

        if re.search(pattern, texte_norm):

            return construire_resultat(
                route="NEW_APPOINTMENT",
                reason="NEW_APPOINTMENT_RULE",
                intention_detaillee=intention_detaillee,
            )

    # --------------------------------------------------------
    # 4. Informations générales
    # --------------------------------------------------------

    for pattern in GENERAL_INFORMATION_PATTERNS:

        if re.search(pattern, texte_norm):

            return construire_resultat(
                route="GENERAL_INFORMATION",
                reason="GENERAL_INFORMATION_RULE",
                intention_detaillee=intention_detaillee,
            )

    # Disponibilité d'un médecin : information, pas nouveau RDV.
    # Les demandes explicites de réservation ont déjà été traitées plus haut.
    if intention_detaillee == "CHECK_AVAILABILITY" and re.search(
        r"\b(?:docteurs?|medecins?|radiologues?|dr)\b", texte_norm
    ):
        return construire_resultat(
            route="GENERAL_INFORMATION",
            reason="DOCTOR_AVAILABILITY_INFORMATION",
            intention_detaillee=intention_detaillee,
        )

    # --------------------------------------------------------
    # 5. Repli sur XLM-RoBERTa V3 + règles
    # --------------------------------------------------------

    if intention_detaillee in {
        "BOOK_APPOINTMENT",
        "CHECK_AVAILABILITY",
    }:

        return construire_resultat(
            route="NEW_APPOINTMENT",
            reason="XLM_ROBERTA",
            intention_detaillee=intention_detaillee,
        )

    if intention_detaillee in {
        "GENERAL_INFO",
        "EXAM_INFO",
    }:

        return construire_resultat(
            route="GENERAL_INFORMATION",
            reason="XLM_ROBERTA",
            intention_detaillee=intention_detaillee,
        )

    # --------------------------------------------------------
    # 6. Demande non reconnue
    # --------------------------------------------------------

    return construire_resultat(
        route="HUMAN_TRANSFER",
        reason="OUT_OF_SCOPE",
        intention_detaillee=intention_detaillee,
    )


# ============================================================
# 7. TEST MANUEL
# ============================================================

if __name__ == "__main__":

    exemples = [
        "Je voudrais réserver une IRM",
        "Je cherche un créneau pour une IRM",
        "Je veux annuler mon rendez-vous",
        "Je voudrais modifier mon rendez-vous",
        "Je veux consulter mon rendez-vous",
        "Quels sont vos horaires d'ouverture ?",
        "Comment se déroule une IRM ?",
        "Je voudrais commander une pizza",
    ]

    print("\n=== MEDCALL-AI : APPOINTMENT ROUTER ===")

    for phrase in exemples:

        resultat = qualifier_demande(phrase)

        print("\nPhrase :", phrase)
        print("Route :", resultat["route"])
        print("Raison :", resultat["reason"])

    print("\n=== FIN DES TESTS MANUELS ===")

# ============================================================
# ROUTAGE DES TROIS RAG MEDCALL-AI
# ============================================================

def traiter_demande_rag(
    question,
    intention,
    entites=None
):
    """
    Distribue une demande vers le RAG approprié.

    Les demandes de réservation sont laissées au
    gestionnaire de dialogue et à SQLite.

    Aucune écriture dans la base de données.
    """

    from src.rag.general_generator import generer_reponse
    from src.rag.doctor_generator import generer_reponse_medecin
    from src.rag.exam_generator import generer_reponse_examen

    if not isinstance(question, str) or not question.strip():
        return {
            "status": "EMPTY_QUESTION",
            "answer": "Pouvez-vous reformuler votre question ?",
            "module": None,
        }

    entites = entites or {}
    texte = normaliser_texte(question)

    # Détecter les formulations concernant un médecin.
    # Le texte est déjà normalisé, donc "Dr." devient "dr".
    concerne_medecin = bool(re.search(
        r"\b(?:medecins?|docteurs?|radiologues?|dr)\b",
        texte,
    ))

    # Les demandes de réservation ne doivent
    # jamais déclencher un booking directement.
    if intention == "BOOK_APPOINTMENT":
        return {
            "status": "BOOKING_DIALOG_REQUIRED",
            "answer": (
                "Je vais vous aider à organiser "
                "votre rendez-vous."
            ),
            "module": "BOOKING",
        }

    # Disponibilité d'un médecin.
    if (
        intention == "CHECK_AVAILABILITY"
        and concerne_medecin
    ):
        reponse = generer_reponse_medecin(
            question,
            top_k=3
        )
        return {
            "status": reponse.get("status", "SUCCESS"),
            "answer": reponse.get("answer", ""),
            "module": "DOCTOR_RAG",
            "details": reponse,
        }

    # Disponibilité d'un examen : le service consulte réellement SQLite.
    # Aucune réservation n'est créée à ce stade.
    if intention == "CHECK_AVAILABILITY":
        return traiter_disponibilite_examen(
            question=question,
            entites=entites,
            limite=3,
        )

    # Questions sur les examens.
    if intention == "EXAM_INFO":
        reponse = generer_reponse_examen(
            question=question,
            modalite=entites.get("modality"),
            anatomie=entites.get("anatomy"),
            top_k=3
        )

        return {
            "status": reponse.get("status", "SUCCESS"),
            "answer": reponse.get("answer", ""),
            "module": "EXAM_RAG",
            "details": reponse,
        }

    # Questions générales ou sur les médecins.
    if intention == "GENERAL_INFO":
        if concerne_medecin:
            reponse = generer_reponse_medecin(
                question,
                top_k=3
            )
            module = "DOCTOR_RAG"
        else:
            reponse = generer_reponse(
                question,
                top_k=3
            )
            module = "GENERAL_RAG"

        if isinstance(reponse, str):
            reponse = {
                "status": "SUCCESS",
                "answer": reponse
            }

        return {
            "status": reponse.get("status", "SUCCESS"),
            "answer": reponse.get("answer", ""),
            "module": module,
            "details": reponse,
        }

    return {
        "status": "UNKNOWN_INTENT",
        "answer": (
            "Je n'ai pas bien compris votre demande. "
            "Pouvez-vous préciser ?"
        ),
        "module": None,
    }

# ============================================================
# MEDCALL-AI — DISPONIBILITES REELLES SQLITE
# ============================================================

def traiter_disponibilite_examen(
    question,
    entites=None,
    date=None,
    heure=None,
    limite=3
):
    """
    Relie le routeur au calendrier SQLite.

    Parcours :
    question -> entités -> matcher -> exam_service
             -> configuration -> disponibilités SQLite

    Cette fonction ne réserve jamais de créneau.
    """

    from src.exams.entity_extractor import extraire_entites
    from src.exams.exam_service import consulter_examen

    if not isinstance(question, str) or not question.strip():
        return {
            "module": "EXAM_AVAILABILITY",
            "status": "EMPTY_QUESTION",
            "answer": "Quel examen souhaitez-vous effectuer ?",
            "details": None,
        }

    if entites is None:
        entites = extraire_entites(question)

    date = date or entites.get("date")
    heure = heure or entites.get("time")

    resultat = consulter_examen(
        entites=entites,
        question=question,
        date=date,
        heure=heure,
        limite=limite
    )

    status = resultat.get("status", "UNKNOWN")

    if status == "SLOTS_FOUND":
        return {
            "module": "EXAM_AVAILABILITY",
            "status": status,
            "answer": resultat["message"],
            "exam": resultat.get("exam"),
            "slots": resultat.get("slots", []),
            "details": resultat,
        }

    if status == "NOT_BOOKABLE":
        return {
            "module": "EXAM_AVAILABILITY",
            "status": status,
            "answer": resultat.get(
                "message",
                "Cet examen n'est pas actuellement réservable."
            ),
            "exam": resultat.get("exam"),
            "slots": [],
            "details": resultat,
        }

    if status == "NO_SLOTS":
        return {
            "module": "EXAM_AVAILABILITY",
            "status": status,
            "answer": resultat.get(
                "message",
                "Aucun créneau disponible trouvé."
            ),
            "exam": resultat.get("exam"),
            "slots": [],
            "details": resultat,
        }

    # Cas d'une vérification pour une date et
    # une heure précises.
    if "available" in resultat:

        slot = resultat.get("slot")
        disponible = bool(resultat["available"])

        return {
            "module": "EXAM_AVAILABILITY",
            "status": status,
            "answer": resultat.get(
                "message",
                "Disponibilité vérifiée."
            ),
            "exam": resultat.get("exam"),
            "slots": [slot] if disponible and slot else [],
            "details": resultat,
        }

    # Cas d'ambiguïté : ne jamais choisir un examen
    # arbitrairement.
    return {
        "module": "EXAM_AVAILABILITY",
        "status": status,
        "answer": resultat.get(
            "message",
            "Pouvez-vous préciser l'examen souhaité ?"
        ),
        "exam": resultat.get("exam"),
        "slots": [],
        "details": resultat,
    }
