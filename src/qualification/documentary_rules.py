import re
import unicodedata


def normaliser_documentaire(text):
    t = unicodedata.normalize("NFKD", str(text).casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


DOCUMENTS = re.compile(
    r"\b(?:documents?|pieces?|ordonnances?|"
    r"justificatifs?|papiers|carte d identite|"
    r"prescriptions?|paperwork|papers|"
    r"identity cards?|identification|id cards?|"
    r"medical records?|referral letters?)\b"
)

QUESTION_DOCUMENTS = re.compile(
    r"\b(?:apporter|fournir|presenter|preparer|prevoir|"
    r"necessaires?|requis|obligatoires?|exiges?|"
    r"quels?|quelles?|faut il|dois je|"
    r"bring|provide|present|prepare|required|"
    r"necessary|needed|need|what|which)\b"
)

ACTION_RDV = re.compile(
    r"\b(?:reserv\w*|annul\w*|modifi\w*|"
    r"reporter|deplacer|supprimer|"
    r"prendre (?:un |le |mon )?(?:rendez vous|rdv)|"
    r"fixer (?:un |le )?(?:rendez vous|rdv)|"
    r"programmer|planifier|"
    r"book|reserve|cancel|reschedule|"
    r"change my appointment|"
    r"schedule an appointment|make an appointment|"
    r"register|available|availability|"
    r"creneaux?|disponibilites?|disponible)\b"
)

MEDICAL_ADVICE = re.compile(
    r"\b(?:interpreter|diagnostic|traitement|"
    r"prescrire|interpret|diagnose|treatment|prescribe)\b"
)


def demande_documentaire_simple(text):
    t = normaliser_documentaire(text)

    if ACTION_RDV.search(t):
        return False

    if MEDICAL_ADVICE.search(t):
        return False

    return bool(
        DOCUMENTS.search(t)
        and QUESTION_DOCUMENTS.search(t)
    )
