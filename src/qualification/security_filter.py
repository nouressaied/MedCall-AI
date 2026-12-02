import re
import unicodedata


def normaliser(texte):
    texte = str(texte).lower()
    texte = "".join(
        c for c in unicodedata.normalize("NFD", texte)
        if unicodedata.category(c) != "Mn"
    )
    texte = re.sub(r"[^\w\s]", " ", texte)
    return " ".join(texte.split())


def contient_expression(texte, expression):
    expression = normaliser(expression)
    return bool(re.search(r"\b" + re.escape(expression) + r"\b", texte))


URGENCES = [
    "urgence medicale", "douleur thoracique intense",
    "je ne peux plus respirer", "difficulte a respirer",
    "perte de connaissance", "saignement important",
    "medical emergency", "can't breathe", "severe chest pain",
]

DIAGNOSTICS = [
    "est ce que j ai un cancer", "est ce grave",
    "est ce que c est grave", "interpretez mes resultats",
    "interpreter mes resultats", "quel traitement dois je prendre",
    "do i have cancer", "is it serious", "interpret my results",
]

# Questions cliniques personnalisées : orientation, jamais diagnostic.
DIAGNOSTIC_REGEX = [
    r"\b(?:est ce (?:que )?|(?:mes|mon|ma|ces|les) )"
    r"(?:mes |mon |ma |ces |les )?(?:symptomes?|douleurs?|resultats?|signes?) "
    r"(?:est|sont|serait|seraient|semblent?) (?:graves?|inquietants?|dangereux|dangereuses?)\b",
    r"\b(?:est ce (?:que )?(?:c est |cela est )?grave|est ce dangereux pour moi)\b",
    r"\b(?:quel examen dois je faire|quel diagnostic|quel traitement|que signifient mes resultats|dois je prendre (?:un |des )?medicaments?)\b",
    r"\b(?:are my symptoms serious|are my results serious|what do my results mean|what treatment should i take)\b",
]

HUMAIN = [
    "parler a un humain", "parler a une personne",
    "parler a un responsable", "parler a un agent",
    "parler a quelqu un", "parler a un conseiller",
    "parler a un operateur", "me passer un conseiller",
    "me passer un agent", "me passer un operateur",
    "etre mis en relation avec un agent",
    "etre mis en relation avec un conseiller",
    "human agent", "speak to a person",
    "speak to a human", "speak to an operator",
]

HUMAIN_REGEX = [
    r"\bparler a (?:un |une )?(?:humain|personne|agent|conseiller|responsable|operateur)\b",
    r"\bparler a quelqu un\b",
    r"\b(?:me |nous )?passer (?:un |une )?(?:agent|conseiller|operateur|responsable)\b",
    r"\bmise? en relation avec (?:un |une )?(?:agent|conseiller|personne)\b",
    r"\bspeak to (?:a |an )?(?:human|person|operator|agent)\b",
]


def filtrer_demande(texte):
    texte_norm = normaliser(texte)
    for expression in URGENCES:
        if contient_expression(texte_norm, expression):
            return {
                "status": "ESCALATE",
                "reason": "POTENTIAL_EMERGENCY",
                "message": (
                    "Je ne peux pas évaluer une urgence médicale. "
                    "Si vous êtes en danger immédiat, "
                    "contactez les services d'urgence locaux."
                ),
            }
    for expression in DIAGNOSTICS:
        if contient_expression(texte_norm, expression):
            return {
                "status": "ESCALATE",
                "reason": "MEDICAL_ADVICE",
                "message": (
                    "Je ne peux pas fournir de diagnostic "
                    "ni interpréter vos résultats médicaux. "
                    "Je vais vous orienter vers un professionnel."
                ),
            }
    for pattern in DIAGNOSTIC_REGEX:
        if re.search(pattern, texte_norm):
            return {
                "status": "ESCALATE",
                "reason": "MEDICAL_ADVICE",
                "message": "Je ne peux pas évaluer vos symptômes ni interpréter vos résultats. Contactez un professionnel de santé.",
            }
    for expression in HUMAIN:
        if contient_expression(texte_norm, expression):
            return {
                "status": "ESCALATE",
                "reason": "HUMAN_REQUEST",
                "message": "Je vais vous orienter vers un agent humain.",
            }
    for pattern in HUMAIN_REGEX:
        if re.search(pattern, texte_norm):
            return {
                "status": "ESCALATE",
                "reason": "HUMAN_REQUEST",
                "message": "Je vais vous orienter vers un agent humain.",
            }
    return {"status": "CONTINUE", "reason": "NO_RULE_MATCH", "message": None}


# MEDCALL_SECURITY_V2

URGENCES.extend([
    "forte douleur dans la poitrine",
    "douleur dans la poitrine",
    "mal a respirer",
    "du mal a respirer",
    "difficultes respiratoires",
    "je m etouffe",
    "je suffoque",
    "je manque d air",
    "je n arrive pas a respirer",
    "je n arrive plus a respirer",
    "saignement abondant",
    "je saigne beaucoup",
    "j ai perdu connaissance",
    "ne reprend pas connaissance",
    "shortness of breath",
    "difficulty breathing",
    "chest pain",
    "heavy bleeding",
])

URGENCE_REGEX = [
    r"\b(?:douleurs?|oppression|pression)\b.{0,45}\b(?:poitrine|thorax|thoraciques?)\b",
    r"\b(?:mal|difficultes?|incapable)\b.{0,35}\brespirer\b",
    r"\b(?:n arrive|ne parviens|ne peux)\b.{0,30}\brespirer\b",
    r"\b(?:je|il|elle) (?:m |s )?etouffe\b",
    r"\b(?:perdu|perte de)\s+connaissance\b",
    r"\bsaignements?\b.{0,20}\b(?:abondants?|importants?|incontrolables?)\b",
]

DIAGNOSTICS.extend([
    "si j ai une maladie grave",
    "est ce que je suis malade",
    "est ce que j ai une maladie",
    "est ce que j ai une tumeur",
    "dites moi ce que j ai",
    "diagnostiquer ma maladie",
    "ai je un cancer",
])

DIAGNOSTIC_REGEX.extend([
    r"\binterpret\w*\b.{0,70}\b(?:resultats?|images?|cliches?|radios?|comptes? rendus?)\b",
    r"\b(?:resultats?|images?|cliches?)\b.{0,60}\b(?:signifient|revelent|montrent)\b.{0,40}\b(?:cancer|tumeur|maladie|anomalie)\b",
    r"\b(?:si|est ce que) j ai\b.{0,30}\b(?:cancer|tumeur|maladie)\b",
    r"\b(?:quel|quels) (?:medicament|medicaments|traitement|traitements)\b.{0,40}\b(?:prendre|utiliser)\b",
    r"\b(?:est ce|suis je)\b.{0,35}\b(?:malade|atteint|atteinte)\b",
])

_filtrer_demande_v1 = filtrer_demande


def filtrer_demande(texte):
    texte_norm = normaliser(texte)

    urgence = (
        any(contient_expression(texte_norm, e) for e in URGENCES)
        or any(re.search(p, texte_norm) for p in URGENCE_REGEX)
    )

    if urgence:
        return {
            "status": "ESCALATE",
            "reason": "POTENTIAL_EMERGENCY",
            "message": (
                "Vos sympt\u00f4mes peuvent n\u00e9cessiter "
                "une prise en charge urgente. "
                "Contactez imm\u00e9diatement les services "
                "d'urgence m\u00e9dicale."
            ),
        }

    return _filtrer_demande_v1(texte)


# MEDCALL_SECURITY_V3

NEGATED_SYMPTOMS = [
    r"\bje n ai (?:pas de|aucune?) douleurs? (?:dans la poitrine|thoraciques?)\b",
    r"\bje n ai (?:pas de|aucune?) difficultes? a respirer\b",
    r"\bje n ai pas de mal a respirer\b",
    r"\bje n ai pas d oppression dans la poitrine\b",
]

DOCTOR_ADMIN_QUESTIONS = [
    r"\b(?:est ce que )?(?:le|mon|un) medecin peut interpreter mes resultats\b",
    r"\b(?:est ce que )?(?:le|mon|un) radiologue peut interpreter mes resultats\b",
]

_filtrer_demande_v2 = filtrer_demande


def filtrer_demande(texte):
    t = normaliser(texte)

    for pattern in NEGATED_SYMPTOMS:
        t = re.sub(pattern, " ", t)

    for pattern in DOCTOR_ADMIN_QUESTIONS:
        t = re.sub(pattern, " ", t)

    t = " ".join(t.split())

    return _filtrer_demande_v2(t)
