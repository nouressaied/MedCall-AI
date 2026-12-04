"""MedCall-AI : application intégrée avec réservations SQLite réelles.

Lancement depuis la racine du projet : python app.py

- texte: ... : simulation d'une phrase
- micro      : microphone -> Whisper (français)
- nouveau    : nouvelle conversation
- quitter    : terminer

Toutes les opérations utilisent uniquement data/database/medcall.db.
Une sauvegarde SQLite automatique est effectuée au lancement.
"""

from pathlib import Path
import sqlite3
from time import monotonic
from datetime import datetime as _horodatage
import re
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from src.storage import database as _database
from src.storage.database import get_connection
from src.storage.booking import reserver_creneau
from src.storage.doctor_availability import verifier_disponibilite_medecin

from src.agent.booking_dialogue import BookingDialogue
from src.agent.smart_booking_dialogue import SmartBookingDialogue
from src.agent.orchestrator import MedCallOrchestrator
from src.agent.booking_wp4_bridge import repondre_avec_secours_wp4
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.decision_validator import valider_plan_lecture
from src.agent.tool_executor import execute_booking_plan
from src.agent.wp6_contract import build_booking_contract, validate_contract, safe_log_contract
from src.agent.context_guard import (
    classify_information_interruption, refers_to_previous_doctor,
    cannot_answer_clarification, clarification_response,
)
from src.audio.microphone import enregistrer_microphone
from src.audio.stt import transcrire_audio
from src.audio.tts import parler
from src.exams.entity_extractor import extraire_entites
from src.qualification.intent_classifier import classifier_intention
from src.qualification.intent_resolver import resoudre_intention
from src.qualification.appointment_router import qualifier_demande, traiter_demande_rag
from src.qualification.security_filter import filtrer_demande
from src.translation.translator import traduire_vers_anglais
from src.storage.appointment_management import rechercher_rendez_vous, annuler_rendez_vous
from src.agent.booking_dialogue import _date_preferee, _extraire_heure_demandee



# Base principale UNIQUEMENT. Aucun fichier medcall_test.db n'est utilisé.
ROOT = Path(__file__).resolve().parent
BASE_PRINCIPALE = ROOT / "data" / "database" / "medcall.db"


def _copier_base_sqlite(source, destination):
    """Sauvegarde cohérente même si SQLite utilise WAL."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(source), timeout=15) as src:
        with sqlite3.connect(str(destination), timeout=15) as dst:
            src.backup(dst)


def initialiser_calendrier():
    """Sélectionne medcall.db et crée une sauvegarde automatique au lancement."""
    if not BASE_PRINCIPALE.is_file():
        raise FileNotFoundError(f"Base SQLite introuvable : {BASE_PRINCIPALE}")
    horodatage = _horodatage.now().strftime("%Y%m%d_%H%M%S_%f")
    sauvegarde = BASE_PRINCIPALE.with_name(f"medcall_backup_{horodatage}.db")
    _copier_base_sqlite(BASE_PRINCIPALE, sauvegarde)
    _database.DB_PATH = BASE_PRINCIPALE
    with get_connection() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        attendues = {'appointments', 'slots', 'appointment_cancellations'}
        if not attendues.issubset(tables):
            raise RuntimeError("Migration incomplète : tables manquantes : " + str(attendues - tables))
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("SQLite integrity_check a échoué")
        total = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    print("[CALENDRIER] Base principale :", BASE_PRINCIPALE)
    print("[SAUVEGARDE]", sauvegarde)
    print("[CALENDRIER] Rendez-vous actifs :", total)
    print("[INFO] Les annulations par nom, date et heure ne vérifient pas l’identité.")


def nouveau_dialogue():
    """Active booking.py : verifications et transaction atomique."""
    return SmartBookingDialogue(allow_booking=True, booking_function=reserver_creneau)


# Fonctions de consultation des médecins reprises du app.py historique.
def normaliser_reponse(texte):
    texte = texte.strip().lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    texte = re.sub(r"[^\w\s]", " ", texte)

    return " ".join(texte.split())

MOIS_FR = (
    "",
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
def date_orale(date_iso):
    try:
        d = datetime.strptime(
            date_iso,
            "%Y-%m-%d"
        )
        return (
            f"{d.day} "
            f"{MOIS_FR[d.month]} "
            f"{d.year}"
        )
    except (ValueError, TypeError):
        return str(date_iso)

def heure_orale(hhmm):
    try:
        h, m = map(int, hhmm.split(":"))

        return (
            f"{h} heures"
            + (f" {m:02d}" if m else "")
        )

    except (ValueError, AttributeError):
        return str(hhmm)

def _medecins_mentionnes(texte):
    """Recherche robuste aux variantes STT (Emira/Amira, Bensalem/Ben Salem).

    N'utilise pas les noms codés en dur. En cas d'ambiguïté,
    on ne sélectionne aucun médecin automatiquement.
    """
    question = normaliser_reponse(texte)
    mots_question = question.split()
    question_compacte = "".join(mots_question)

    with get_connection() as conn:
        medecins = [dict(row) for row in conn.execute(
            "SELECT doctor_id, full_name FROM doctors WHERE active = 1"
        ).fetchall()]

    candidats = []
    for medecin in medecins:
        nom = normaliser_reponse(medecin["full_name"])
        nom = re.sub(r"\b(?:demo|dr|docteur)\b", " ", nom)
        parties = [m for m in nom.split() if len(m) >= 4]
        if not parties:
            continue

        # Prénom, nom composé ou nom fusionné par la transcription.
        expressions = parties + ["".join(parties)]
        if len(parties) > 1:
            expressions.append("".join(parties[1:]))

        exact = any(
            re.search(r"\b" + re.escape(partie) + r"\b", question)
            for partie in parties
        )
        exact = exact or any(
            expr in question_compacte
            for expr in expressions if len(expr) >= 6
        )

        # Fuzzy token léger : évite de sélectionner par un petit mot banal.
        meilleur = 1.0 if exact else 0.0
        if not exact:
            suites = list(mots_question)
            suites += [
                "".join(mots_question[i:i + 2])
                for i in range(len(mots_question) - 1)
            ]
            for expression in expressions:
                if len(expression) < 5:
                    continue
                for morceau in suites:
                    if abs(len(morceau) - len(expression)) > 2:
                        continue
                    meilleur = max(
                        meilleur,
                        SequenceMatcher(None, expression, morceau).ratio()
                    )

        if meilleur >= 0.80:
            candidats.append((meilleur, medecin))

    if not candidats:
        return []

    candidats.sort(key=lambda item: item[0], reverse=True)
    # Deux candidats très proches : ne pas deviner.
    if len(candidats) > 1 and candidats[0][0] - candidats[1][0] < 0.08:
        return [item[1] for item in candidats[:2]]
    return [candidats[0][1]]

def _demande_disponibilite_medecin(texte):
    """Reconnaît une question sur un médecin, sans intercepter une réservation."""
    question = normaliser_reponse(texte)
    if re.search(
        r"\b(reserv\w*|rendez vous|rdv|prendre rendez vous|"
        r"annul\w*|modifi\w*)\b", question
    ):
        return False

    if not re.search(
        r"\b(disponib\w*|libres?|horaires?|planning|travaille\w*|"
        r"travailler|present|presence|consulte|consultation)\b", question
    ):
        return False

    return bool(
        re.search(r"\b(docteurs?|dr|medecins?|radiologues?)\b", question)
        or _medecins_mentionnes(texte)
    )

# MEDCALL_FRENCH_DATES_V1
from src.qualification.french_dates import extraire_date_explicite


def _date_medecin(texte, maintenant, heure=None):
    """Comprend les dates explicites et relatives."""

    explicite = extraire_date_explicite(texte, maintenant)

    if explicite is not None:
        return explicite

    question = normaliser_reponse(texte)
    iso = re.search(r"\b(\d{4}) (\d{2}) (\d{2})\b", question)
    francais = re.search(r"\b(\d{1,2}) (\d{1,2}) (\d{4})\b", question)

    try:
        if iso:
            return datetime(int(iso[1]), int(iso[2]), int(iso[3])).date().isoformat()
        if francais:
            return datetime(int(francais[3]), int(francais[2]), int(francais[1])).date().isoformat()
    except ValueError:
        return "INVALID_DATE"

    if "apres demain" in question:
        return (maintenant.date() + timedelta(days=2)).isoformat()
    if "demain" in question:
        return (maintenant.date() + timedelta(days=1)).isoformat()
    if "aujourd hui" in question or "aujourdhui" in question:
        return maintenant.date().isoformat()

    jours = {
        "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
        "vendredi": 4, "samedi": 5, "dimanche": 6
    }
    for jour, numero in jours.items():
        if re.search(r"\b" + jour + r"\b", question):
            decalage = (numero - maintenant.weekday()) % 7
            if "prochain" in question and decalage == 0:
                decalage = 7
            jour_cible = maintenant.date() + timedelta(days=decalage)
            if heure and decalage == 0:
                h, m = map(int, heure.split(":"))
                if (h, m) <= (maintenant.hour, maintenant.minute):
                    jour_cible += timedelta(days=7)
            return jour_cible.isoformat()
    return None

def _heure_medecin(texte):
    question = normaliser_reponse(texte)
    heure = re.search(
        r"\b([01]?\d|2[0-3])\s*(?:h|heure|heures)\s*([0-5]?\d)?\b",
        question
    )
    if not heure:
        sans_date = re.sub(
            r"\b(?:\d{4} \d{2} \d{2}|\d{1,2} \d{1,2} \d{4})\b",
            " ",
            question
        )
        heure = re.search(
            r"\b([01]?\d|2[0-3]) ([0-5]\d)\b",
            sans_date
        )
    if not heure:
        return None
    return f"{int(heure[1]):02d}:{int(heure[2] or 0):02d}"


# MEDCALL_COLLECTIVE_DOCTORS_V1

from src.storage.doctor_availability import (
    rechercher_medecins_disponibles
)


def _demande_collective_medecins(texte):

    question = normaliser_reponse(texte)

    pluriel = bool(re.search(
        r"\b(?:medecins|docteurs|radiologues)\b",
        question
    ))

    disponibilite = bool(re.search(
        r"\b(?:disponib\w*|libres?|travaille\w*)\b",
        question
    ))

    return pluriel and disponibilite


def _repondre_disponibilite_collective(
    texte, session=None
):

    from zoneinfo import ZoneInfo

    question = normaliser_reponse(texte)

    heure = _heure_medecin(texte)

    maintenant = datetime.now(
        ZoneInfo("Africa/Tunis")
    )

    date = _date_medecin(
        texte, maintenant, heure=heure
    )

    if date == "INVALID_DATE":
        return (
            "La date indiquee est invalide. "
            "Pouvez-vous la reformuler ?"
        )

    # Ne jamais inventer une compatibilite
    # entre un medecin et un examen.
    if re.search(
        r"\b(?:irm|scanner|radiographie|radio|"
        r"echographie|mammographie|doppler|examen)\b",
        question
    ):
        return (
            "Je peux verifier les disponibilites "
            "des medecins, mais leur compatibilite "
            "avec cet examen doit etre confirmee "
            "par le personnel du centre."
        )

    if date is None:

        if session is not None:
            session["pending_doctor_question"] = texte

        return (
            "Pour quelle date souhaitez-vous "
            "verifier les disponibilites des medecins ?"
        )

    resultat = rechercher_medecins_disponibles(
        date, heure
    )

    statut = resultat["status"]

    if session is not None:
        session["pending_doctor_question"] = None

    if statut == "PAST_DATETIME":
        return (
            "La date ou l'heure demandee est deja passee. "
            "Pouvez-vous proposer une date future ?"
        )

    if statut == "INVALID_DATETIME":
        return (
            "La date ou l'heure indiquee est invalide."
        )


    # MEDCALL_CLOSURES_RESPONSE_V1
    if statut == "CENTER_CLOSED":
        return (
            f"Le centre est ferm\u00e9 le {date_orale(date)}. "
            "Aucun m\u00e9decin ne peut \u00eatre propos\u00e9 "
            "pendant cette fermeture."
        )

    if statut == "NO_DOCTORS_AVAILABLE":
        moment = date_orale(date)

        if heure:
            moment += " a " + heure_orale(heure)

        return (
            f"Aucun medecin disponible n'a ete trouve "
            f"pour le {moment} dans notre calendrier."
        )

    if statut != "SUCCESS":
        return (
            "Je ne peux pas verifier ces disponibilites "
            "pour le moment."
        )

    descriptions = []

    for medecin in resultat["doctors"]:

        nom = medecin["full_name"].replace(
            " (DEMO)", ""
        )

        if heure is None:
            nom += (
                ", avec un premier moment libre a "
                + heure_orale(medecin["available_at"])
            )

        descriptions.append(nom)

    moment = date_orale(date)

    if heure:
        moment += " a " + heure_orale(heure)

    return (
        f"Selon notre calendrier, pour le {moment}, "
        "voici les medecins ayant une disponibilite : "
        + "; ".join(descriptions)
        + ". Cela ne garantit pas un rendez-vous "
        "pour un examen precis."
    )


def traiter_disponibilite_medecin(texte, session=None):
    """Répond avec le calendrier SQLite, sans créer de rendez-vous."""
    from zoneinfo import ZoneInfo

    if session is not None:
        session["agent_last_actions"] = [{"tool": "DOCTOR_AVAILABILITY"}]

    if _demande_collective_medecins(texte):
        return _repondre_disponibilite_collective(
            texte, session
        )

    medecins = _medecins_mentionnes(texte)
    if not medecins:
        if session is not None:
            session["pending_doctor_question"] = texte
        return "Pouvez-vous préciser le nom du médecin concerné ?"
    if len(medecins) != 1:
        if session is not None:
            session["pending_doctor_question"] = texte
        return "Plusieurs médecins correspondent. Pouvez-vous préciser le nom complet ?"

    medecin = medecins[0]
    if session is not None:
        session["last_doctor_name"] = medecin["full_name"]
    nom = medecin["full_name"].replace(" (DEMO)", "")
    question = normaliser_reponse(texte)

    # La demande d'horaires habituels ne nécessite pas de date ni d'heure.
    if re.search(r"\b(horaires?|planning|travaille|travailler)\b", question) and not re.search(
        r"\b(disponib\w*|libre)\b", question
    ) and not _heure_medecin(texte) and not re.search(
        r"\b(demain|aujourd hui|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|\d{4})\b", question
    ):
        noms_jours = {1: "lundi", 2: "mardi", 3: "mercredi", 4: "jeudi",
                      5: "vendredi", 6: "samedi", 7: "dimanche"}
        with get_connection() as conn:
            horaires = conn.execute(
                "SELECT weekday, start_time, end_time "
                "FROM doctor_schedules WHERE doctor_id = ? "
                "ORDER BY weekday, start_time",
                (medecin["doctor_id"],)
            ).fetchall()
        if not horaires:
            return f"Aucun horaire habituel n'est renseigné pour {nom}."

        # MEDCALL_NATURAL_DOCTOR_V2

        groupes = {}

        for r in horaires:
            intervalle = (
                r["start_time"],
                r["end_time"]
            )

            groupes.setdefault(
                intervalle, []
            ).append(r["weekday"])

        details = []

        for (debut, fin), jours in groupes.items():

            jours = sorted(set(jours))

            segments = []

            for jour in jours:
                if (
                    segments
                    and jour == segments[-1][-1] + 1
                ):
                    segments[-1].append(jour)
                else:
                    segments.append([jour])

            descriptions = []

            for segment in segments:

                if len(segment) >= 3:

                    descriptions.append(
                        "du "
                        + noms_jours[segment[0]]
                        + " au "
                        + noms_jours[segment[-1]]
                    )

                else:

                    descriptions.append(
                        " et ".join(
                            noms_jours[j]
                            for j in segment
                        )
                    )

            details.append(
                ", ".join(descriptions)
                + " de "
                + heure_orale(debut)
                + " \u00e0 "
                + heure_orale(fin)
            )

        if session is not None:
            session["pending_doctor_question"] = None
            session["last_doctor_query"] = {
                "name": medecin["full_name"],
                "date": None,
                "time": None,
            }

        return (
            f"{nom} consulte "
            + "; ".join(details)
            + "."
        )

    heure = _heure_medecin(texte)
    maintenant = datetime.now(ZoneInfo("Africa/Tunis"))
    date = _date_medecin(texte, maintenant, heure=heure)

    if date == "INVALID_DATE":
        return "La date indiquée est invalide. Pouvez-vous la reformuler ?"
    if date is None:
        if session is not None:
            session["pending_doctor_question"] = texte
        return f"Pour quelle date voulez-vous vérifier la disponibilité de {nom} ?"
    if heure is None:
        if session is not None:
            session["pending_doctor_question"] = texte
        return f"À quelle heure voulez-vous vérifier la disponibilité de {nom} ?"

    resultat = verifier_disponibilite_medecin(
        nom=medecin["full_name"], date=date, heure=heure
    )
    statut = resultat["status"]

    if session is not None:
        if statut in {
            "AVAILABLE",
            "DOCTOR_BUSY",
            "DOCTOR_UNAVAILABLE",
            "OUTSIDE_WORKING_HOURS"
        }:
            session["last_doctor_query"] = {
                "name": medecin["full_name"],
                "date": date,
                "time": heure
            }
        else:
            session.pop("last_doctor_query", None)

    if session is not None:
        session["pending_doctor_question"] = None
    print("\n[DISPONIBILITE MEDECIN]")
    print("Médecin :", nom)
    print("Date :", date)
    print("Heure :", heure)
    print("Statut :", statut)

    moment = f"le {date_orale(date)} à {heure_orale(heure)}"
    if statut == "AVAILABLE":
        return (
            f"Oui, {nom} est disponible {moment}. "
            "Il reste \u00e0 v\u00e9rifier "
            "les disponibilit\u00e9s pour votre examen."
        )

    if statut == "CENTER_CLOSED":
        return (
            f"Le centre est ferm\u00e9 le {date_orale(date)}. "
            f"{nom} ne peut pas recevoir de patient au centre "
            "pendant cette fermeture."
        )

    if statut == "OUTSIDE_WORKING_HOURS":
        return f"{nom} ne travaille pas {moment}."
    if statut == "DOCTOR_UNAVAILABLE":
        return f"{nom} est indiqué comme absent {moment}."
    if statut == "DOCTOR_BUSY":
        return f"{nom} a déjà un rendez-vous qui couvre {moment}."
    if statut == "PAST_DATETIME":
        return "La date et l'heure demandées sont déjà passées."
    return "Je ne peux pas confirmer cette disponibilité. Veuillez contacter le secrétariat."

INTENTIONS_RDV = {"BOOK_APPOINTMENT", "CHECK_AVAILABILITY"}
ETATS_ACTIFS = {
    "EXAM_TO_CONFIRM",
    "EXAM_CONFIRMED",
    "SLOT_SELECTED",
    "AWAITING_CONFIRMATION",
}


def afficher_et_prononcer(texte):
    print("\nMEDCALL-AI :", texte)
    try:
        parler(texte)
    except Exception as erreur:
        print("[TTS] Lecture impossible :", erreur)


# Llama pilote uniquement les outils en lecture, les transactions restent protégées.
# MEDCALL_RAG_BUDGET_COORDINATION_V1
_AGENT_WP6 = MedCallOrchestrator(
    model="llama3.1:8b",
    timeout=12,
    use_ollama=False,
    doctor_handler=traiter_disponibilite_medecin
)
_CENTRAL_WP6 = CentralAgentPlanner(model="qwen2.5:3b", timeout=30)



def nouvelle_session():
    # La reservation reelle ecrit dans la base selectionnee au demarrage.
    return {
        "booking": nouveau_dialogue(),
        "_preexam_enabled": True,
        "dernier_module": None,
        "dernier_examen": None,
        "pending_doctor_question": None,
        "booking_clarification_pending": False,
        "cancellation": None,
        "last_doctor_name": None,
        "clarification_unknown_count": 0,
    }



# MEDCALL_PERSISTENT_EXAM_CONTEXT_V2

def question_examen_contextuelle(question, session):

    from src.agent.context_guard import (
        norm,
        classify_information_interruption
    )

    entites = extraire_entites(question) or {}

    modalite = entites.get("modality")
    anatomie = entites.get("anatomy")
    lateralite = entites.get("laterality")

    q = norm(question)

    if modalite and anatomie:

        description = f"{modalite} {anatomie}"

        if lateralite:
            description += f" {lateralite}"

        session["dernier_examen"] = {
            "modality": modalite,
            "anatomy": anatomie,
            "laterality": lateralite,
            "description": description,
        }

        session["_wp7_exam"] = description

        return question, entites

    if modalite or anatomie or lateralite:

        session["dernier_examen"] = None

        return question, entites

    mention = bool(re.search(
        r"\b(?:cet examen|cette intervention|"
        r"ce type d examen|pour cela|pour l examen|"
        r"avant l examen|apres l examen|"
        r"pour celui ci|combien de temps dure|"
        r"combien de temps prend|combien (?:de temps )?dure|duree|"
        r"a jeun|jeuner|sans (?:rien )?manger|petit dejeuner|consignes alimentaires|manger avant|boire avant)\b",
        q
    ))

    precedent = session.get("dernier_examen")

    if not precedent:

        booking = session.get("booking")
        memoire = getattr(booking, "memoire", None)
        exam_name = getattr(memoire, "exam_name", None)

        if exam_name:
            precedent = {"description": exam_name}

    if mention and precedent:

        description = precedent["description"]

        question_complete = (
            f"Pour l'examen {description}, {question}"
        )

        session["_wp7_exam"] = description

        return (
            question_complete,
            extraire_entites(question_complete) or {}
        )

    return question, entites


# WP3 — Annulation de démonstration dans medcall.db.
# ATTENTION : nom / date / heure ne prouvent pas l'identité du demandeur.
# Ne pas déployer comme authentification pour un centre médical réel.
def _debut_annulation(session):
    session["cancellation"] = {"step": "NAME"}
    return "Bien sûr. À quel nom le rendez-vous a-t-il été réservé ?"



# MEDCALL_CANCELLATION_V2

def _selection_annulation(session, correspondances):
    ctx = session["cancellation"]

    if not correspondances:
        ctx["step"] = "NAME"

        for key in ("name", "date", "time", "appointment_id"):
            ctx.pop(key, None)

        return (
            "Je ne retrouve pas de rendez-vous correspondant. "
            "Pouvez-vous v\u00e9rifier ou \u00e9peler "
            "le pr\u00e9nom et le nom utilis\u00e9s "
            "lors de la r\u00e9servation ?"
        )

    if len(correspondances) > 1:
        ctx["step"] = "TIME"

        horaires = sorted({
            str(r["slot_time"])[:5]
            for r in correspondances
        })

        if len(horaires) == 1:
            session["cancellation"] = None

            return (
                "Plusieurs rendez-vous correspondent aux "
                "m\u00eames informations. Veuillez contacter "
                "le secr\u00e9tariat."
            )

        return (
            "Plusieurs rendez-vous correspondent \u00e0 cette date. "
            "Pouvez-vous me pr\u00e9ciser l'heure ?"
        )

    rdv = correspondances[0]

    ctx["time"] = str(rdv["slot_time"])[:5]
    ctx["appointment_id"] = rdv["appointment_id"]
    ctx["step"] = "CONFIRM"

    session["_wp7_exam"] = rdv["exam_id"]

    return (
        "J'ai retrouv\u00e9 un rendez-vous au nom indiqu\u00e9, "
        f"le {date_orale(ctx['date'])} "
        f"\u00e0 {heure_orale(ctx['time'])}. "
        "Confirmez-vous son annulation ?"
    )


def _annulation_message(texte, session):
    from src.agent.confirmation import decision_confirmation

    session["_wp7_route"] = "EXISTING_APPOINTMENT"
    session["agent_last_actions"] = [
        {"tool": "CANCELLATION_DIALOGUE"}
    ]

    ctx = session["cancellation"]
    step = ctx["step"]
    norm = normaliser_reponse(texte)

    decision = decision_confirmation(
        texte, "cancellation"
    )

    if norm in {
        "stop", "abandonner", "arreter",
        "laisser tomber", "non merci"
    } or decision == "NO":

        session["cancellation"] = None
        return "Tr\u00e8s bien, votre rendez-vous est conserv\u00e9."

    if step == "NAME":
        nom = re.sub(
            r"^(?:je m['\u2019]appelle|mon nom est|au nom de|c['\u2019]est|nom de)\s+",
            "", texte, flags=re.IGNORECASE
        ).strip(" .,!")

        if (
            len(nom.split()) < 2
            or any(c.isdigit() for c in nom)
            or decision == "YES"
        ):
            return (
                "Pouvez-vous me donner votre "
                "pr\u00e9nom et votre nom ?"
            )

        ctx["name"] = nom
        ctx["step"] = "DATE"

        return "Pour quelle date ?"

    if step == "DATE":
        date = _date_preferee(texte)

        if not date:
            return (
                "Pouvez-vous pr\u00e9ciser la date "
                "de votre rendez-vous ?"
            )

        ctx["date"] = date

        heure = _extraire_heure_demandee(texte)

        correspondances = rechercher_rendez_vous(
            ctx["name"], date, heure
        )

        return _selection_annulation(
            session, correspondances
        )

    if step == "TIME":
        heure = _extraire_heure_demandee(texte)

        if not heure:
            return "A quelle heure est votre rendez-vous ?"

        correspondances = rechercher_rendez_vous(
            ctx["name"], ctx["date"], heure
        )

        if not correspondances:
            return (
                "Je ne retrouve pas de rendez-vous "
                "\u00e0 cette heure. Pouvez-vous la v\u00e9rifier ?"
            )

        return _selection_annulation(
            session, correspondances
        )

    if step == "CONFIRM":
        if decision != "YES":
            return (
                "Souhaitez-vous confirmer l'annulation "
                "ou conserver votre rendez-vous ?"
            )

        resultat = annuler_rendez_vous(
            appointment_id=ctx["appointment_id"],
            patient_name=ctx["name"],
            date=ctx["date"],
            time=ctx["time"],
            confirmation_explicite=True,
        )

        session["cancellation"] = None

        session["agent_last_actions"] = [{
            "tool": "CANCEL_APPOINTMENT",
            "status": resultat.get("status")
        }]

        if resultat.get("success"):
            return (
                "Votre rendez-vous a bien \u00e9t\u00e9 annul\u00e9. "
                "Merci de nous avoir pr\u00e9venus."
            )

        return resultat.get("message") or (
            "L'annulation n'a pas abouti. "
            "Veuillez contacter le secr\u00e9tariat."
        )

    session["cancellation"] = None

    return (
        "La demande d'annulation a \u00e9t\u00e9 interrompue. "
        "Aucun rendez-vous n'a \u00e9t\u00e9 modifi\u00e9."
    )


def demande_dans_perimetre_medcall(texte):
    """Garde-fou WP3 contre les faux positifs XLM-R sur les demandes hors domaine.

    Une forte confiance de classification ne prouve pas que la demande concerne
    l'imagerie médicale. Cette vérification ne s'applique qu'à l'initialisation
    d'un NOUVEAU parcours de réservation, jamais à une clarification en cours.
    """
    t = normaliser_reponse(texte)
    # Ancrages métiers : le contexte et le vocabulaire du centre d'imagerie.
    motifs = (
        r"\b(?:rendez vous|rdv|creneaux?|disponibilites?|disponible)\b",
        r"\b(?:examen|examens|imagerie|radiologie|radiologue|medecin|docteur)\b",
        r"\b(?:genou|epaule|cheville|poignet|coude|hanche|colonne|rachis|"
        r"thorax|abdomen|bassin|cervicales|lombaires|cerveau|crane|sein)\b",
        r"\b(?:irm|irn|mri|scanner|scan|tomodensitometrie|tomo|radiographie|radio|"
        r"echographie|echo|mammographie|doppler|densitometrie|osteodensitometrie)\b",
    )
    if any(re.search(motif, t) for motif in motifs):
        return True
    # « Je voudrais réserver » sans objet : clarification possible ; en revanche
    # « commander une pizza » ne doit jamais démarrer un dialogue médical.
    if re.fullmatch(
        r"(?:bonjour )?(?:je (?:veux|voudrais|souhaite) )?"
        r"(?:reserver|prendre un rendez vous|prendre rdv|une reservation)\s*",
        t,
    ):
        return True
    return False



def _question_hors_reservation(texte):
    """Détecte une NOUVELLE question explicite sans confondre heure et horaires.

    Exemples : "Quels sont vos horaires d'ouverture ?" est une nouvelle
    question ; "je préfère 14 heures" est un choix de créneau.
    Ne décide jamais d'une opération d'écriture SQLite.
    """
    t = normaliser_reponse(texte)
    if re.search(
        r"\b(?:horaires? d ouverture|heures? d ouverture|"
        r"quand (?:est ce que )?vous (?:etes|ouvrez)|"
        r"a quelle heure (?:ouvrez|fermez)|"
        r"(?:quel(?:s|les)?|donnez moi|je veux connaitre|je voudrais connaitre) "
        r"(?:vos |les )?horaires? (?:d ouverture|du centre)|"
        r"(?:adresse|localisation|tarifs?|prix|paiements?|carte bancaire|parking)"
        r")\b", t,
    ):
        return "GENERAL_INFO"
    # Détecter aussi documents / ordonnance et préparation pour l'examen.
    return classify_information_interruption(texte)


def _traiter_interruption_reservation(texte, session):
    """Répond à une question annexe tout en conservant le rendez-vous en cours."""
    intention = _question_hors_reservation(texte)
    if not intention:
        return None
    print("[WP3 CHANGEMENT SUJET]", intention, "| reservation conservee")
    question = texte
    entites = extraire_entites(texte)
    if intention == "EXAM_INFO":
        question, entites = question_examen_contextuelle(texte, session)
    resultat = traiter_demande_rag(question=question, intention=intention, entites=entites)
    session["_last_intent"] = intention
    session["_wp7_route"] = "GENERAL_INFORMATION"
    session["agent_last_actions"] = [{"tool": resultat.get("module"), "status": resultat.get("status")}]
    reponse = resultat.get("answer") or "Je ne dispose pas de cette information."
    return reponse + " Nous pouvons ensuite reprendre votre réservation."


# WP6_CENTRAL_AGENT_BEGIN

def _repondre_booking_avec_trace(dialogue, texte, session=None):
    """Le WP6 planifie, valide, exécute, puis observe la transition métier."""
    etat = dialogue.memoire.booking_state
    # Second barrier at the business tool boundary: a final confirmation
    # cannot reach the booking executor without the fixed script for this exam.
    from src.agent import preexam_safety as preexam
    if preexam.enabled(session) and etat == "AWAITING_CONFIRMATION" and not preexam.passed(session, dialogue):
        if preexam.current(session)[0] is not dialogue:
            raise RuntimeError("PREEXAM_CONTEXT_MISMATCH")
        answer = preexam.question(session) if preexam.pending(session) else preexam.begin(session)
        return {"status": "PREEXAM_SAFETY_REQUIRED", "answer": answer}
    creneaux = len(getattr(dialogue, "creneaux_proposes", []) or [])
    plan = _CENTRAL_WP6.plan(
        texte, "NEW_APPOINTMENT", booking_state=etat, slots_available=creneaux,
        days_available=len(getattr(dialogue, "_offered_days", ()) or ()))
    print("[AGENT CENTRAL] appels:", plan.llm_calls)
    resultat, appels_wp4, trace = execute_booking_plan(
        plan, dialogue, texte, fallback=repondre_avec_secours_wp4)
    print("[AGENT VALIDATION]", trace["reason"])
    print("[AGENT EXECUTION] outil protégé")
    print("[WP4 LLM CALLS]", appels_wp4)
    total = plan.llm_calls + appels_wp4
    print("[TOUR LLM CALLS]", total)
    if session is not None:
        session["_wp7_status"] = resultat.get("status")
    contrat = build_booking_contract(plan, dialogue, resultat, trace, total)
    if session is not None and isinstance(session.get("_wp5_last"), dict):
        _wp5 = session["_wp5_last"]
        contrat["sentiment"] = {
            "label": _wp5["label"], "source": _wp5["source"],
            "frustration_score": _wp5["frustration_score"],
            "threshold": _wp5["threshold"], "target": _wp5["target"],
        }
    validate_contract(contrat)
    if session is not None:
        session["agent_last_actions"] = [trace]
        session["_wp7_route"] = "NEW_APPOINTMENT"
        session["_wp7_exam"] = (contrat.get("exam") or {}).get("exam_id")
    print("[WP6 JSON UNIFIE]", __import__("json").dumps(safe_log_contract(contrat), ensure_ascii=False))
    return resultat

# WP6_CENTRAL_AGENT_END


def traiter_message(texte, session):
    """Route la parole transcrite, tout en gardant l'état entre les tours."""
    texte = (texte or "").strip()
    if not texte:
        return "Je n'ai pas entendu votre demande. Pouvez-vous répéter ?"

    # Priorité au dialogue d'annulation déjà commencé : ne pas reclassifier
    # les noms ni les dates par XLM-RoBERTa.
    if session.get("cancellation") is not None:
        return _annulation_message(texte, session)

    filtre = filtrer_demande(texte)
    if filtre.get("status") == "ESCALATE":
        session["booking"] = nouveau_dialogue()
        session["pending_doctor_question"] = None
        session["booking_clarification_pending"] = False
        return filtre.get("message") or "Cette demande nécessite l'intervention d'un agent humain."

    # MEDCALL_CONVERSATION_V3: safe deterministic context before neural routing.
    from src.agent.conversation_v3 import (courtesy, abandon, new_booking_abandon, exam_reference, strong_existing_anchor, existing_followup, explicit_demo_cancel)
    from src.qualification.appointment_router import normaliser_texte, EXISTING_APPOINTMENT_PATTERNS, demande_hors_perimetre
    q = normaliser_texte(texte)
    active = (session.get("booking_clarification_pending") or
              session["booking"].memoire.booking_state in ETATS_ACTIFS)
    if active and not session.get("_existing_v4") and not session.get("cancellation") and new_booking_abandon(texte):
        session["booking"] = nouveau_dialogue()
        session["booking_clarification_pending"] = False
        session.pop("_wp2_temporal_pending", None)
        session["_wp7_status"] = "CANCELLED"
        return "D'accord, j'abandonne cette demande. Aucun nouveau rendez-vous n'a été enregistré."
    from src.agent.conversation_v3 import correction_context
    if (not session.get("_existing_v4") and not session.get("cancellation")
            and correction_context(texte, session["booking"])):
        resultat = _repondre_booking_avec_trace(session["booking"], texte, session=session)
        session["_wp7_status"] = resultat["status"]
        session["_wp7_route"] = "NEW_APPOINTMENT"
        session["booking_clarification_pending"] = resultat["status"] == "EXAM_REQUIRED"
        if resultat["status"] == "CANCELLED":
            session["booking"] = nouveau_dialogue()
        return resultat["answer"]
    if courtesy(texte) and not session.get("pending_doctor_question") and not session.get("_existing_v4"):
        if active:
            return "Avec plaisir. Nous pouvons poursuivre votre demande lorsque vous êtes prêt."
        return "Avec plaisir. Puis-je vous aider pour autre chose ?"
    # Existing record references may not turn into a new booking. In an active
    # new booking, keep its own confirmation/change phrases in the business dialogue.
    existing = (not demande_hors_perimetre(texte) and
                any(re.search(pattern, q) for pattern in EXISTING_APPOINTMENT_PATTERNS) and
                (not active or strong_existing_anchor(texte)))
    existing_follow = (not active and session.get("existing_appointment_guidance") and existing_followup(texte))
    from src.agent.existing_v4 import enabled as v4_enabled, handle as existing_v4, KEY as existing_key
    if v4_enabled() and (session.get(existing_key) or (existing and not active)):
        session.pop("existing_appointment_guidance", None)
        session.pop("_wp2_temporal_pending", None)
        return existing_v4(texte, session)
    if existing or existing_follow:
        session["_wp7_route"] = "EXISTING_APPOINTMENT"
        if not active and existing and explicit_demo_cancel(texte):
            # Preserve the original demonstration flow; no claim of authentication.
            session.pop("existing_appointment_guidance", None)
            return _debut_annulation(session)
        if not active:
            session["existing_appointment_guidance"] = True
            session["pending_doctor_question"] = None
            session.pop("last_doctor_query", None)
        session.pop("_wp2_temporal_pending", None)
        session["agent_last_actions"] = [{"tool": "EXISTING_APPOINTMENT_GUIDANCE", "status": "IDENTITY_REQUIRED"}]
        return ("Pour consulter ou modifier un rendez-vous existant, le secrétariat doit vérifier votre identité. "
                "Aucun rendez-vous n'a été modifié.")
    session.pop("existing_appointment_guidance", None)
    if not active and not session.get("pending_doctor_question") and exam_reference(texte):
        previous = session.get("dernier_examen")
        if not previous:
            session["_wp7_route"] = "GENERAL_INFORMATION"
            return "De quel examen souhaitez-vous parler ?"
        question = f"Pour l'examen {previous['description']}, {texte}"
        entites = {k: previous.get(k) for k in ("modality", "anatomy", "laterality")}
        resultat = traiter_demande_rag(question=question, intention="EXAM_INFO", entites=entites)
        session["_last_intent"] = "EXAM_INFO"
        session["_wp7_route"] = "GENERAL_INFORMATION"
        session["agent_last_actions"] = [{"tool": resultat.get("module"), "status": resultat.get("status")}]
        return resultat.get("answer") or "Je ne dispose pas de cette information."

    # Une question annexe explicite est traitée SANS réinitialiser l'agent.
    # La confirmation de réservation restera requise avant toute écriture.
    if (session.get("booking_clarification_pending") or
            session["booking"].memoire.booking_state in ETATS_ACTIFS):
        interruption = _traiter_interruption_reservation(texte, session)
        if interruption is not None:
            return interruption


    # MEDCALL_DOCTOR_CONTEXT_FIX_V1

    dernier_medecin = session.get("last_doctor_query")

    if (
        dernier_medecin
        and not session.get("pending_doctor_question")
        and not session.get("booking_clarification_pending")
        and session["booking"].memoire.booking_state not in ETATS_ACTIFS
    ):
        q = normaliser_reponse(texte)

        heure_seule = bool(re.fullmatch(
            r"(?:et\s+)?(?:a\s+)?"
            r"(?:[01]?\d|2[0-3])"
            r"\s*(?:h|heure|heures)"
            r"\s*(?:[0-5]?\d)?",
            q
        ))

        if heure_seule:
            nouvelle_heure = _heure_medecin(texte)

            if nouvelle_heure:
                question_complete = (
                    "Le docteur "
                    + dernier_medecin["name"]
                    + " est-il disponible le "
                    + dernier_medecin["date"]
                    + " a "
                    + nouvelle_heure.replace(":", "h")
                    + " ?"
                )

                return traiter_disponibilite_medecin(
                    question_complete,
                    session=session
                )


    dernier = session.get("last_doctor_query")

    if (
        dernier
        and not session.get("cancellation")
        and not session.get("pending_doctor_question")
        and not session.get("booking_clarification_pending")
        and session["booking"].memoire.booking_state
            not in ETATS_ACTIFS
    ):

        from src.agent.context_guard import norm

        q = norm(texte)

        suivi = re.fullmatch(
            r"(?:et\s+)?(?:le\s+)?"
            r"(lundi|mardi|mercredi|jeudi|vendredi|"
            r"samedi|dimanche|demain|apres demain)"
            r"(?:\s+(matin|apres midi|soir))?"
            r"(?:\s+a\s+(\d{1,2})"
            r"\s*(?:h|heure|heures)"
            r"\s*(\d{2})?)?",
            q
        )

        if suivi:

            jour = suivi.group(1)
            periode = suivi.group(2)

            heure = _heure_medecin(texte)

            if periode and not heure:

                # Do not inherit an incompatible hour.
                question = (
                    f"Pour {dernier['name']}, "
                    f"{jour} {periode}, "
                    "vers quelle heure souhaitez-vous venir ?"
                )

                return question

            heure = heure or dernier.get("time")

            question_complete = (
                f"Le docteur {dernier['name']} "
                f"est-il disponible {jour}"
            )

            if heure:
                question_complete += (
                    " a " + heure.replace(":", "h")
                )

            session["_wp7_route"] = "GENERAL_INFORMATION"

            return traiter_disponibilite_medecin(
                question_complete + " ?",
                session=session
            )


    session.pop("last_doctor_query", None)

    # Reprise contextuelle des demandes sur un médecin, SANS classifier
    # "Est-il disponible ?" comme disponibilité d'un examen.
    # Aucun médecin n'est deviné : il doit avoir été identifié auparavant.
    if (session.get("last_doctor_name")
            and refers_to_previous_doctor(texte)
            and not _medecins_mentionnes(texte)):
        question_complete = f"Docteur {session['last_doctor_name']}, {texte}"
        print("[CONTEXTE MEDECIN] médecin précédent conservé")
        return traiter_disponibilite_medecin(question_complete, session=session)

    # Une question sur un médecin peut se poursuivre en plusieurs tours.
    attente_medecin = session.get("pending_doctor_question")
    if attente_medecin:
        if normaliser_reponse(texte) in {"annuler", "abandonner", "stop"}:
            session["pending_doctor_question"] = None
            return "Très bien, j'arrête cette recherche de disponibilité."
        question_complete = attente_medecin + " " + texte
        print("[CONTEXTE MEDECIN] question reconstruite")
        return traiter_disponibilite_medecin(question_complete, session=session)

    dialogue = session["booking"]

    # WP3 : une précision attendue appartient au dialogue de réservation
    # déjà ouvert. Elle ne constitue pas une nouvelle demande EXAM_INFO.
    # Exemple STT : « IRN du genou de bouche » -> « IRM du genou gauche ».
    if session.get("booking_clarification_pending"):
        if normaliser_reponse(texte) in {
            "annuler", "j annule", "abandonner", "stop", "laisser tomber"
        }:
            session["booking"] = nouveau_dialogue()
            session["booking_clarification_pending"] = False
            return "Très bien, votre demande de rendez-vous est annulée."

        # Éviter la boucle "Quelle région ?" lorsque le patient ne sait pas.
        if cannot_answer_clarification(texte):
            réponse = clarification_response(texte, session.get("clarification_unknown_count", 0))
            session["clarification_unknown_count"] = session.get("clarification_unknown_count", 0) + 1
            session["_wp7_status"] = "UNKNOWN_INFORMATION"
            print("[WP6 CLARIFICATION] UNKNOWN_INFORMATION | NO_LLM | NO_WRITE")
            return réponse
        session["clarification_unknown_count"] = 0
        resultat = _repondre_booking_avec_trace(dialogue, texte, session=session)
        print("[CLARIFICATION RDV]", resultat["status"])
        # Tant qu'une clarification reste nécessaire, garder le contexte.
        session["booking_clarification_pending"] = resultat["status"] in {
            "EXAM_REQUIRED", "NEED_CLARIFICATION", "AMBIGUOUS_EXAM",
            "MISSING_MODALITY", "MISSING_ANATOMY", "NOT_FOUND"
        }
        if resultat["status"] in {
            "SIMULATED_CONFIRMATION", "CONFIRMED", "CANCELLED"
        }:
            session["booking"] = nouveau_dialogue()
            session["booking_clarification_pending"] = False
        return resultat["answer"]

    # Un « oui », « non », « le deuxième », un horaire ou un nom doit
    # être interprété dans son contexte, sans passer par XLM-RoBERTa.
    if dialogue.memoire.booking_state in ETATS_ACTIFS:
        resultat = _repondre_booking_avec_trace(dialogue, texte, session=session)
        print("[DIALOGUE]", resultat["status"])

        # MEDCALL_WP6_KEEP_BOOKING_CONTEXT
        if resultat["status"] == "EXAM_REJECTED":
            session["booking_clarification_pending"] = True
            print("[CONTEXTE] Reservation conservee, nouvel examen attendu")

        if resultat["status"] in {"SIMULATED_CONFIRMATION", "CONFIRMED", "CANCELLED"}:
            # La démonstration est finie. Une nouvelle demande peut commencer
            # sans risquer d'utiliser les anciennes données de réservation.
            session["booking"] = nouveau_dialogue()
        return resultat["answer"]

    # A misheard anatomy ('IRM du jeûne') is not a food-preparation question.
    from src.agent.conversation_v3 import fasting_question
    if (re.match(r"^(?:bonjour )?je (?:voudrais|souhaite|veux)\b", q)
            and re.search(r"\birm (?:du|de|d) jeun(?:e)?\b", q)
            and not fasting_question(texte)
            and not re.search(r"\b(?:rendez vous|rdv|reserver|reservation)\b", q)):
        session['_wp7_route'] = 'NEW_APPOINTMENT'
        session['_wp7_status'] = 'EXAM_CLARIFICATION_REQUIRED'
        return "J'ai bien entendu IRM, mais pas la région du corps. Souhaitez-vous prendre rendez-vous ? Précisez l'examen souhaité."

    # Première phrase d'une nouvelle demande : pipeline NLP complet.
    anglais = traduire_vers_anglais(texte, langue_source="fr")
    # MEDCALL_WP2_WP3_CANDIDATE: opt-in, baseline remains default.
    import os
    candidate_enabled = os.environ.get("MEDCALL_WP2_WP3_CANDIDATE") == "1"
    if candidate_enabled:
        from src.qualification.wp2_wp3_candidate import adapt_v3, resolve_candidate
        anglais, _ = adapt_v3(texte, anglais)
    prediction = classifier_intention(anglais)
    session["_wp7_confidence"] = prediction.get("score")
    resolution = resoudre_intention(anglais, prediction)
    if candidate_enabled:
        resolution = resolve_candidate(texte, resolution)

    # MEDCALL_WP3_DOCUMENT_APP_V1
    from src.qualification.documentary_rules import demande_documentaire_simple

    if demande_documentaire_simple(texte):
        resolution = {
            **resolution,
            "intent": "GENERAL_INFO",
            "decision": "CONTEXT_RULE",
            "rule": "ADMIN_DOCUMENTARY_QUESTION_FR",
            "clarification_recommandee": False
        }

    if (classify_information_interruption(texte) == "EXAM_INFO"
            and not demande_documentaire_simple(texte)
            and re.search(r"\b(?:comment se deroule|comment se passe|combien (?:de temps )?dure|combien de temps prend|duree|a jeun|jeuner|sans (?:rien )?manger|petit dejeuner|consignes alimentaires|manger avant|boire avant|preparation)\b", normaliser_reponse(texte))
            and not re.search(r"\b(?:rendez vous|rdv|reserver|reservation|creneaux?|disponib\w*)\b", normaliser_reponse(texte))
            and not _demande_disponibilite_medecin(texte)):
        resolution = {**resolution, "intent": "EXAM_INFO", "decision": "CONTEXT_RULE",
                      "clarification_recommandee": False}
    intention = resolution["intent"]
    session["_last_intent"] = intention
    print("[TRADUCTION] OK")
    print("[XLM-R]", prediction["intent"], f"({prediction['score']:.1%})")
    print("[INTENTION FINALE]", intention, "via", resolution["decision"])


    # MEDCALL_ADMINISTRATIVE_INFO_V1
    from src.qualification.administrative_info import (
        repondre_administratif
    )

    administratif = repondre_administratif(texte)

    if administratif is not None:

        session["_wp7_route"] = "GENERAL_INFORMATION"

        session["agent_last_actions"] = [{
            "tool": "ADMINISTRATIVE_INFO",
            "status": administratif["status"]
        }]

        print(
            "[ADMINISTRATIVE INFO]",
            administratif["intent"],
            administratif["status"]
        )

        return administratif["answer"]

    qualification = qualifier_demande(texte, intention_detaillee=intention)
    session["_wp7_route"] = qualification["route"]
    if qualification["route"] == "HUMAN_TRANSFER" or (qualification["route"] == "NEW_APPOINTMENT" and not demande_dans_perimetre_medcall(texte)):
        session["_wp7_route"] = "HUMAN_TRANSFER"
        return "Assistance humaine nécessaire."
    # WP6 : l'agent sélectionne un outil après le routage obligatoire du WP3.
    # Les parcours sensibles restent entièrement confiés au dialogue éprouvé.

    question_plan = texte

    if qualification["route"] == "GENERAL_INFORMATION":

        documentaire = classify_information_interruption(texte)

        if intention == "EXAM_INFO" or documentaire == "EXAM_INFO":

            question_plan, _ = question_examen_contextuelle(
                texte, session
            )

            if question_plan != texte:
                intention = "EXAM_INFO"
                session["_last_intent"] = intention
                print("[CONTEXTE EXAMEN] reference resolue")

    plan_wp6 = _AGENT_WP6.planifier(
        question_plan,
        qualification["route"],
        intention
    )
    print("[AGENT WP6]", plan_wp6.tool, "|", plan_wp6.reason)
    session["agent_last_decision"] = plan_wp6.decision
    session["agent_llm_calls"] = plan_wp6.llm_calls
    print("[AGENT JSON] décision structurée disponible")
    print("[AGENT LLM CALLS]", plan_wp6.llm_calls)
    if (qualification["route"] == "GENERAL_INFORMATION"
            and (plan_wp6.steps or (
                not _demande_disponibilite_medecin(texte)
                and not resolution.get("clarification_recommandee")
                and plan_wp6.tool in {"GENERAL_RAG", "EXAM_RAG", "DOCTOR_RAG", "IDENTIFY_EXAM"}
            ))):
        question_agent = question_plan
        if plan_wp6.tool == "EXAM_RAG":
            question_agent, _ = question_examen_contextuelle(texte, session)
        outil_wp6 = _AGENT_WP6.executer(plan_wp6, question_agent, session)
        if outil_wp6.get("handled"):
            print("[AGENT OUTIL]", outil_wp6["tool"])
            return outil_wp6["answer"]
        print("[AGENT REPLI]", outil_wp6.get("reason"))

    if qualification["route"] == "EXISTING_APPOINTMENT":
        if v4_enabled():
            return existing_v4(texte, session)
        # Le libre-service ne prend en charge que l'annulation.
        # Consultation et modification restent soumises à une vérification
        # et un flux séparé qui ne sont pas encore implémentés.
        if explicit_demo_cancel(texte):
            return _debut_annulation(session)
        session["existing_appointment_guidance"] = True
        return ("Le secrétariat doit vérifier votre identité pour traiter ce rendez-vous existant. "
                "Aucun rendez-vous n'a été modifié.")
    # WP3 — Quatrieme branche : demandes hors du perimetre medical.
    # Le modele XLM-R V3 n'a pas de classe OUT_OF_SCOPE : il peut attribuer
    # BOOK_APPOINTMENT avec > 95 % de confiance a « commander une pizza ».
    # On rejette une NOUVELLE reservation sans indice d'imagerie medicale,
    # mais on ne bloque jamais une clarification de reservation en cours.
    if qualification["route"] == "NEW_APPOINTMENT" and not demande_dans_perimetre_medcall(texte):
        print("[WP3] HUMAN_TRANSFER | OUT_OF_SCOPE | rejet du faux positif XLM-R")
        return (
            "Je peux vous aider pour les examens et les rendez-vous du centre "
            "d'imagerie. Pour une autre demande, veuillez contacter le service concerne."
        )
    if qualification["route"] == "HUMAN_TRANSFER":
        if qualification.get("reason") == "OUT_OF_SCOPE_RULE":
            print("[WP3] HUMAN_TRANSFER | OUT_OF_SCOPE | exclusion domaine")
            return (
                "Je peux vous aider pour les examens et les rendez-vous du centre "
                "d'imagerie. Pour une autre demande, veuillez contacter le service concerné."
            )
        return "Je ne peux pas traiter cette demande automatiquement. Veuillez contacter le secrétariat."

    # Les horaires et disponibilités des médecins sont interrogés dans SQLite.
    # Le routage spécial précède les RAG et ne déclenche jamais de réservation.
    if _demande_disponibilite_medecin(texte):
        print("[MODULE] DOCTOR_AVAILABILITY (SQLite)")
        return traiter_disponibilite_medecin(texte, session=session)

    if resolution.get("clarification_recommandee"):
        session["_wp7_status"] = "INTENT_UNCERTAIN"
        return "Je n'ai pas bien compris votre demande. Pouvez-vous la préciser ?"

    # La disponibilité d'un examen se consulte avec SQLite sans écriture ;
    # la réservation multi-tours est réservée à BookingDialogue.
    if intention == "BOOK_APPOINTMENT":
        session["booking"] = nouveau_dialogue()
        resultat = _repondre_booking_avec_trace(session["booking"], texte, session=session)
        print("[BOOKING]", resultat["status"])
        session["booking_clarification_pending"] = resultat["status"] in {
            "EXAM_REQUIRED", "NEED_CLARIFICATION", "AMBIGUOUS_EXAM",
            "MISSING_MODALITY", "MISSING_ANATOMY", "NOT_FOUND"
        }
        entites_initiales = extraire_entites(texte)
        if entites_initiales.get("modality") and entites_initiales.get("anatomy"):
            session["dernier_examen"] = {
                "modality": entites_initiales["modality"],
                "anatomy": entites_initiales["anatomy"],
                "description": f"{entites_initiales['modality']} du {entites_initiales['anatomy']}",
            }
        return resultat["answer"]

    question_rag = texte
    entites_rag = extraire_entites(texte)
    if intention == "EXAM_INFO":
        question_rag, entites_rag = question_examen_contextuelle(texte, session)
        if question_rag != texte:
            print("[CONTEXTE EXAMEN] question reconstruite")

    resultat = traiter_demande_rag(
        question=question_rag,
        intention=intention,
        entites=entites_rag,
    )
    session["agent_last_actions"] = [{"tool": resultat.get("module"), "status": resultat.get("status")}]
    print("[MODULE]", resultat.get("module"), "|", resultat.get("status"))
    return resultat.get("answer") or "Je n'ai pas trouvé de réponse fiable à cette question."


# MEDCALL_WP5_INTEGRATION_V1
# Détection exécutée localement, sans appel Llama ni modification du calendrier.
from src.frustration import WP5Detector as _WP5Detector
_WP5_ENGINE = None
_traiter_message_sans_wp5 = traiter_message



# MEDCALL_WP7_INTEGRATION_V1
from src.agent import wp7 as _wp7

def _predict_wp5_for_wp7(texte):
    global _WP5_ENGINE
    if _WP5_ENGINE is None:
        try:
            _WP5_ENGINE = _WP5Detector()
        except (ImportError, OSError, RuntimeError, ValueError):
            print("[WP5] Repli lexical")
            _WP5_ENGINE = _WP5Detector(load_neural=False)
    result = _WP5_ENGINE.predict(texte)
    print("[WP5]", {k: result[k] for k in ("label","frustration_score","source","target")})
    return result

# MEDCALL_GLOBAL_LLM_BUDGET_V1
from src.agent.llm_budget import llm_turn, budget_snapshot

# MEDCALL_WP2_TEMPORAL_CONFIRMATION_V1
from src.audio.temporal_confirmation import confirmer_temporel


def _core_avec_confirmation_temporelle(texte, session):
    session["_temporal_checked"] = bool(session.get("_wp2_from_audio") or session.get("_wp2_temporal_pending"))
    return confirmer_temporel(
        texte,
        session,
        _traiter_message_sans_wp5,
        from_audio=session.get("_wp2_from_audio", False)
    )


def traiter_resultat_stt(resultat, session):
    session["_wp2_from_audio"] = True
    session["_wp2_stt_words"] = resultat.get("words", [])

    try:
        texte = resultat.get("transcription", "")
        original = resultat.get("transcription_originale", texte)
        session["_preexam_original_transcript"] = original
        correction = (resultat.get("transcription_corrigee") or "").strip()
        accepte = resultat.get("status") == "ACCEPT"

        if original and (correction or not accepte):
            try:
                safety = _wp7.original_safety(original, filtrer_demande)
            except Exception:
                return _wp7.transfer(session, "SECURITY_FILTER_FAILURE", monotonic())
            session["_wp7_original_safety"] = {
                "status": safety["status"], "reason": safety["reason"]
            }
            if safety["status"] == "ESCALATE":
                # Le filtre WP7 vérifie aussi une éventuelle urgence dans la correction.
                return traiter_message(correction or original, session, securite_originale=safety)

        if not accepte:
            return _wp7.audio_failure(session)

        return traiter_message(correction or texte, session)

    finally:
        session.pop("_wp2_from_audio", None)
        session.pop("_wp2_stt_words", None)
        session.pop("_preexam_original_transcript", None)



def traiter_message(texte, session, *, securite_originale=None):
    def securite(message):
        decision = filtrer_demande(message)
        if securite_originale and decision.get("reason") != "POTENTIAL_EMERGENCY":
            return securite_originale
        return decision

    with llm_turn():
        try:
            return _wp7.turn(
                texte, session,
                _core_avec_confirmation_temporelle,
                _predict_wp5_for_wp7,
                securite
            )
        finally:
            budget = budget_snapshot()
            session["_llm_budget"] = budget
            print("[GLOBAL LLM BUDGET]", budget)



def main():
    session = nouvelle_session()
    print("=== MEDCALL-AI — APPLICATION INTÉGRÉE, CALENDRIER SQLITE ACTIF ===")
    print("Commandes : micro | texte: votre demande | nouveau | quitter")
    afficher_et_prononcer("Bonjour, bienvenue chez MedCall. Comment puis-je vous aider ?")

    while True:
        entree = input("\nPATIENT > ").strip()
        commande = entree.lower()
        if commande in {"quitter", "quit", "exit"}:
            print("Conversation terminée.")
            break
        if commande == "nouveau":
            session = nouvelle_session()
            afficher_et_prononcer("Nouvelle conversation. Comment puis-je vous aider ?")
            continue
        if not entree:
            continue
        resultat = None

        if commande == "micro":
            try:
                chemin = enregistrer_microphone(duree=7)
                resultat = transcrire_audio(chemin)
                texte = resultat["transcription"]
                if texte.strip():
                    print("[STT] Transcription acceptee")
                    print(f"[PATIENT - TRANSCRIPTION] {texte}")
                else:
                    print("[STT] Audio rejete - repetition ou transfert WP7")
            except Exception as erreur:
                print("[AUDIO]", type(erreur).__name__)
                afficher_et_prononcer(_wp7.audio_failure(session))
                continue
        elif commande.startswith("texte:"):
            texte = entree.split(":", 1)[1].strip()
        elif Path(entree.strip('"')).is_file():
            try:
                resultat = transcrire_audio(entree.strip('"'))
                texte = resultat["transcription"]
                if texte.strip():
                    print("[STT] Transcription acceptee")
                    print(f"[PATIENT - TRANSCRIPTION] {texte}")
                else:
                    print("[STT] Audio rejete - repetition ou transfert WP7")
            except Exception as erreur:
                print("[AUDIO]", type(erreur).__name__)
                afficher_et_prononcer(_wp7.audio_failure(session))
                continue
        else:
            # Saisie directe pratique pour les noms, dates et réponses brèves.
            texte = entree

        try:
            if resultat is not None:
                reponse = traiter_resultat_stt(resultat, session)
            else:
                reponse = traiter_message(texte, session)
        except Exception as erreur:
            print("[ERREUR]", type(erreur).__name__)
            reponse = "Une erreur technique est survenue. Veuillez reformuler votre demande."
        afficher_et_prononcer(reponse)


if __name__ == "__main__":
    initialiser_calendrier()
    main()

# MEDCALL_NAME_RECOVERY_V1
