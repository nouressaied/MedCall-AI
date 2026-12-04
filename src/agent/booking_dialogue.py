"""MedCall-AI : dialogue de reservation d'imagerie.

Les propositions sont lues depuis SQLite. Aucun appel a reserver_creneau
sans accord explicite. Les ecritures sont desactivees par defaut.

Usage :
    from src.agent.booking_dialogue import BookingDialogue
    agent = BookingDialogue()  # Mode simulation / pas d'ecriture
    print(agent.repondre("Je voudrais une IRM du genou droit"))

L'application peut injecter une fonction de reservation et autoriser
les ecritures UNIQUEMENT dans un contexte explicitement maitrise.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Callable, Optional

from src.agent.conversation_memory import ConversationMemory
from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites
from src.qualification.appointment_router import traiter_disponibilite_examen
from src.storage.availability import (
    verifier_disponibilite, rechercher_creneaux_par_date
)


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", str(texte or "").lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", texte).split())


# Priorité : refus et demandes de modification avant les confirmations.
# Une expression ambiguë ne doit jamais valider une réservation.
AFFIRMATIONS = {
    "oui", "oui exactement", "oui c est ca", "oui c est bien ca",
    "oui c est exactement ca", "oui c est cela", "oui c est bien cela",
    "oui tout a fait", "oui absolument", "oui bien sur",
    "oui effectivement", "oui parfaitement", "oui je confirme",
    "oui je confirme ce rendez vous",
    "oui je confirme mon rendez vous",
    "je confirme mon rendez vous",
    "je confirme ce rendez vous",
     "oui je valide", "oui ca me convient",
    "oui ca me va", "oui c est parfait", "exactement", "tout a fait",
    "absolument", "bien sur", "effectivement", "parfait", "parfaitement",
    "c est exact", "c est bien ca", "c est ca", "c est bien cela",
    "c est exactement cela", "c est correct", "c est parfait",
    "cela me convient", "ca me convient", "ca me convient parfaitement",
    "ca me va", "ca marche", "je confirme", "je confirme ce rendez vous",
    "je valide", "je suis d accord", "d accord", "daccord", "ok", "okay",
    "ok parfait", "ok je confirme", "oui merci", "oui merci beaucoup",
    "c est bon pour moi", "cela me va tres bien", "oui c est exactement ca",
    "oui c est exactement ce que je souhaite", "oui avec plaisir", "oui c est ce que je veux",
    "oui je suis d accord", "oui tres bien", "oui nickel",
    "oui ca me convient parfaitement", "oui sans probleme",
    "oui sans souci", "oui evidemment",
}

REFUS = {
    "non", "non merci", "non pas du tout", "non ce n est pas ca",
    "non ce n est pas cela", "ce n est pas ca", "ce n est pas correct",
    "ce n est pas exact", "je refuse", "je ne confirme pas",
    "non je ne confirme pas", "je ne souhaite pas confirmer",
    "je ne veux pas confirmer", "finalement non", "non finalement",
    "je prefere annuler", "je souhaite annuler", "je veux annuler",
    "j annule", "annuler", "annulez", "annulez tout",
    "laissez tomber", "je laisse tomber", "j abandonne", "abandonner",
    "stop", "arretez", "non je souhaite annuler",
    "non pas celui la", "je ne veux plus reserver", "je ne souhaite plus reserver",
    "finalement je ne souhaite pas confirmer",
    "non finalement je ne souhaite pas confirmer", "je renonce",
}

HESITATIONS = {
    "peut etre", "je ne sais pas", "je vais reflechir", "je dois verifier",
    "attendez", "un instant", "pas encore", "je ne suis pas sur",
    "je ne suis pas sure", "je vais voir", "je vous redis", "laissez moi reflechir",
    "je dois demander", "j hesite",
}


def _demande_modification(texte):
    t = _normaliser(texte)
    return bool(re.search(
        r"\b(?:changer|modifier|decaler|reporter|autre date|autre jour|"
        r"autre horaire|autre heure|autre creneau|plutot|"
        r"pas cette date|pas cet horaire)\b", t,
    ))


def _hesitation(texte):
    t = _normaliser(texte)
    if t in HESITATIONS:
        return True
    return bool(re.search(
        r"\b(?:peut etre|je ne sais pas|je vais reflechir|je dois verifier|"
        r"pas encore|je ne suis pas sur|je ne suis pas sure|attendez|"
        r"je vais voir|je vous redis|pour le moment)\b", t,
    ))


def _non(texte):
    t = _normaliser(texte)
    if not t:
        return False
    if t in REFUS:
        return True
    if any(re.search(motif, t) for motif in (
        r"\bje ne (?:veux|souhaite|peux) pas confirmer\b",
        r"\bje ne confirme pas\b",
        r"\bje ne valide pas\b",
        r"\bje ne (?:veux|souhaite) plus reserver\b",
        r"\bje (?:veux|souhaite|prefere) annuler\b",
        r"\bj annule\b",
        r"\b(?:annulez|annuler|abandonner)\b",
        r"\blaissez tomber\b",
        r"\bje refuse\b",
        r"\bfinalement non\b",
    )):
        return True
    if re.match(r"^non\b", t):
        # « Non, plutôt vendredi » = demande de modification, pas annulation.
        return not _demande_modification(t)
    return False


def _oui(texte):
    t = _normaliser(texte)
    if not t or _non(t) or _demande_modification(t) or _hesitation(t):
        return False
    if t in AFFIRMATIONS:
        return True
    # Variantes combinées fréquentes à l'oral :
    # « Oui, absolument, je confirme », « Tout à fait, je confirme ».
    # Le contrôle utilise fullmatch et exclut toute négation en amont.
    if re.fullmatch(
        r"(?:(?:oui|ouais|oui bien sur|oui exactement|oui absolument|"
        r"oui tout a fait|tout a fait|absolument|exactement|bien sur) "
        r")?(?:je confirme(?: ce rendez vous| cette demande)?|je valide)",
        t,
    ):
        return True
    return any(re.fullmatch(motif, t) is not None for motif in (
        r"oui(?: bien evidemment| evidemment| avec plaisir| volontiers|"
        r" sans probleme| sans souci)?",
        r"oui (?:je confirme|je valide|c est bien ca|c est exact|"
        r"c est parfait|ca me convient)(?: merci)?",
        r"(?:tout a fait|absolument|exactement)(?: oui)?",
        r"(?:ca|cela) me convient(?: tres bien| parfaitement)?",
        r"c est bon(?: pour moi)?",
        r"d accord(?: tres bien| parfait)?",
    ))


def _extraire_heure_demandee(texte):
    """Heure demandee explicitement, sans interpreter les numeros de dates."""
    t = _normaliser(texte)
    # "14 heures", "14 h 30", "14h", "14:30".
    match = re.search(r"\b([01]?\d|2[0-3])\s*(?:heures?|h)\s*([0-5]?\d)?\b", t)
    if match:
        return f"{int(match.group(1)):02d}:{int(match.group(2) or 0):02d}"
    match = re.search(r"\b([01]?\d|2[0-3])\s*:\s*([0-5]\d)\b", str(texte))
    if match:
        return f"{int(match.group(1)):02d}:{int(match.group(2)):02d}"
    return None


def _date_orale(iso):
    try:
        d = datetime.strptime(str(iso), "%Y-%m-%d")
        mois = ("janvier", "février", "mars", "avril", "mai", "juin",
                "juillet", "août", "septembre", "octobre", "novembre", "décembre")
        jours = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
        return f"{jours[d.weekday()]} {d.day} {mois[d.month-1]} {d.year}"
    except (ValueError, TypeError):
        return str(iso)


def _heure_orale(hhmm):
    try:
        h, m = map(int, str(hhmm)[:5].split(":"))
        return f"{h} heures" + (f" {m:02d}" if m else "")
    except (ValueError, TypeError, AttributeError):
        return str(hhmm)


def _date_preferee(texte):
    """Résout une date exprimée librement, dans le fuseau de Tunis.

    Le module datetime_extractor reste prioritaire pour les dates complètes.
    Cette fonction gère notamment « demain » et les jours de semaine.
    """
    from src.exams.datetime_extractor import extraire_date_heure

    extraction = extraire_date_heure(texte) or {}
    if extraction.get("date"):
        return extraction["date"]

    t = _normaliser(texte)
    aujourd_hui = datetime.now(ZoneInfo("Africa/Tunis")).date()
    if re.search(r"\b(apres demain|apres demain matin)\b", t):
        return (aujourd_hui + timedelta(days=2)).isoformat()
    if re.search(r"\bdemain\b", t):
        return (aujourd_hui + timedelta(days=1)).isoformat()
    if re.search(r"\b(aujourd hui|aujourdhui)\b", t):
        return aujourd_hui.isoformat()

    jours = {
        "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
        "vendredi": 4, "samedi": 5, "dimanche": 6,
    }
    for mot, numero in jours.items():
        if re.search(rf"\b{mot}\b", t):
            delta = (numero - aujourd_hui.weekday()) % 7
            if "semaine prochaine" in t:
                lundi_suivant = aujourd_hui + timedelta(days=7 - aujourd_hui.weekday())
                return (lundi_suivant + timedelta(days=numero)).isoformat()
            # "vendredi prochain" : prochain jour correspondant strictement futur.
            if delta == 0:
                delta = 7
            return (aujourd_hui + timedelta(days=delta)).isoformat()
    return None


def _sans_preference(texte):
    t = _normaliser(texte)
    return bool(re.search(
        r"\b(pas de preference|n importe quand|au plus tot|"
        r"des que possible|premiere disponibilite|prochains creneaux|"
        r"proposez moi|vous avez quoi)\b", t
    ))


def _demande_autre_date(texte):
    t = _normaliser(texte)
    return bool(re.search(
        r"\b(une autre date|autre jour|autres dates|"
        r"autre date|changer de date|a une autre date)\b", t
    ))


def _periode_semaine(texte):
    """Comprend cette semaine, la semaine prochaine et les jours disponibles."""
    t = _normaliser(texte)
    if re.search(r"\b(semaine prochaine|la semaine qui vient)\b", t):
        return "NEXT"
    if re.search(
        r"\b(cette semaine|dans la semaine|jours disponibles|"
        r"quels jours|quel jour|quand etes vous disponibles)\b", t
    ):
        return "CURRENT"
    return None


def _entites_memoire(memoire):
    return {
        "modality": memoire.modality,
        "anatomy": memoire.anatomy,
        "laterality": memoire.laterality,
        "date": memoire.date,
        "time": memoire.time,
    }


def _au_nom(nom):
    nom = str(nom or '').strip()
    return ("au nom d’" if nom and _normaliser(nom[0]) in 'aeiouy' else 'au nom de ') + nom


def _nom_reservation(texte):
    """Validation minimale de saisie, pas une vérification d'identité."""
    brut = str(texte or "").strip(" .,!;:…\t\n")
    brut = re.sub(
        r"^(?:je m['’]appelle|mon nom est|au nom de|nom de|c['’]est)(?:\s+|$)",
        "", brut, flags=re.IGNORECASE,
    ).strip(" .,!;:…\t\n")
    # STT may insert punctuation between two words of a perfectly valid name.
    brut = ' '.join(re.sub(r"(?<=[^\W\d_])[.,](?=\s|[^\W\d_])", ' ', brut).split())
    nom = _normaliser(brut)
    if (_oui(texte) or _non(texte) or len(nom.split()) < 2
            or any(ch.isdigit() for ch in brut)
            or nom in {"au nom", "mon nom", "je m appelle", "nom de", "c est",
                       "je ne sais pas", "je sais pas", "un instant", "attendez un peu",
                       "mon prenom", "mon nom est", "euh euh", "oui oui"}
            or re.search(r"\b(?:euh|heu|hum|irm|scanner|radiographie|echographie|rendez vous|je suis|je veux|je voudrais|vous etes|j ai annule)\b", nom)
            or not all(c.isalpha() or c in " -'’" for c in brut)):
        return None
    return brut


def _choisir_creneau(texte, creneaux):
    """Sélection prudente : rang ou heure d’un créneau réellement proposé."""
    texte_norm = _normaliser(texte)
    if not texte_norm or not creneaux:
        return None

    identifiants = [str(s["slot_id"]) for s in creneaux]
    for element in re.findall(r"\b\d+\b", texte_norm):
        if element in identifiants:
            return next(s for s in creneaux if str(s["slot_id"]) == element)

    numeros = {
        "premier": 0, "premiere": 0, "1": 0,
        "deuxieme": 1, "second": 1, "seconde": 1, "2": 1,
        "troisieme": 2, "3": 2,
    }
    indice_ordinal = texte_norm.removeprefix("le ").removeprefix("la ").removeprefix("l ")
    if indice_ordinal in numeros and numeros[indice_ordinal] < len(creneaux):
        return creneaux[numeros[indice_ordinal]]
    # Expressions naturelles : « le deuxième horaire me conviendrait ».
    ordinal_mention = re.search(r"\b(premier|premiere|deuxieme|second|seconde|troisieme)\b", texte_norm)
    if ordinal_mention:
        index_ordinal = numeros[ordinal_mention.group(1)]
        if index_ordinal < len(creneaux):
            return creneaux[index_ordinal]

    selection = re.search(r"(?:creneau|option|numero)\s+(\d+)", texte_norm)
    if selection:
        index = int(selection.group(1)) - 1
        if 0 <= index < len(creneaux):
            return creneaux[index]

    matches = []
    for slot in creneaux:
        heure = slot["slot_time"][:5]
        hh, mm = heure.split(":")
        variantes = {
            heure, f"{int(hh)}h", f"{int(hh)} h",
            f"{int(hh)} heures", f"{int(hh)} heure",
            f"{int(hh)}h{mm}", f"{int(hh)} h {mm}",
        }
        if mm == "00":
            variantes.add(f"{int(hh)}")
        variantes_normalisees = [_normaliser(x) for x in variantes]
        if any(
            re.search(rf"(?<!\w){re.escape(v)}(?!\w)", texte_norm)
            for v in variantes_normalisees if v
        ):
            matches.append(slot)
    # Une heure peut exister a plusieurs dates : ne pas choisir arbitrairement.
    return matches[0] if len(matches) == 1 else None


@dataclass
class BookingDialogue:
    """Machine a etats de dialogue : une instance par conversation patient."""

    memoire: ConversationMemory = field(default_factory=ConversationMemory)
    creneaux_proposes: list = field(default_factory=list)
    allow_booking: bool = False
    booking_function: Optional[Callable] = None

    def _rep(self, status, answer, **extra):
        if status in {"CANCELLED", "CONFIRMED", "SIMULATED_CONFIRMATION"}:
            self._v7_reuse_name = self._v7_choose_field = False
            self._v9_field_hint = None
            self._v9_clarifications = 0
        if (status == "PATIENT_NAME_REQUIRED" and getattr(self, '_v7_reuse_name', False)
                and self.memoire.booking_state == 'SLOT_SELECTED' and self.memoire.patient_name):
            self._v7_reuse_name = False
            status, answer = 'AWAITING_CONFIRMATION', self._confirmation_naturelle()
        return {
            "status": status,
            "answer": answer,
            "booking_state": self.memoire.booking_state,
            "exam_id": self.memoire.exam_id,
            "slot_id": self.memoire.slot_id,
            **extra,
        }

    def _rechercher_semaine(self, periode):
        """Recherche les JOURS libres, à partir de la disponibilité réelle SQLite.

        Un jour n'est annoncé que si au moins un créneau réservable y existe.
        Aucun créneau n'est supprimé de SQLite et aucun horaire n'est inventé.
        """
        if not self.memoire.exam_id:
            return self._rep("EXAM_REQUIRED", "Quel examen souhaitez-vous effectuer ?")

        aujourd_hui = datetime.now(ZoneInfo("Africa/Tunis")).date()
        debut_semaine = aujourd_hui - timedelta(days=aujourd_hui.weekday())
        if periode == "NEXT":
            debut_semaine += timedelta(days=7)
        fin_semaine = debut_semaine + timedelta(days=6)
        debut = max(aujourd_hui, debut_semaine)

        # Lire les disponibilités jour par jour, pour ne pas manquer un jour
        # à cause d'une limite globale de résultats.
        jours_libres = []
        jour = debut
        while jour <= fin_semaine:
            dispos = rechercher_creneaux_par_date(
                self.memoire.exam_id, jour.isoformat(), limite=1
            )
            if dispos:
                jours_libres.append(jour)
            jour += timedelta(days=1)

        self.creneaux_proposes.clear()
        self.memoire.date = None
        self.memoire.time = None

        periode_dite = "la semaine prochaine" if periode == "NEXT" else "cette semaine"
        if not jours_libres:
            return self._rep(
                "NO_DAYS_ON_WEEK",
                f"Je ne trouve aucun jour avec un créneau disponible {periode_dite} "
                "pour cet examen. Souhaitez-vous essayer une autre semaine "
                "ou connaître les prochains rendez-vous possibles ?",
            )

        from src.agent.conversation_v3 import compact_days
        liste = compact_days(jours_libres)

        return self._rep(
            "DAYS_PROPOSED",
            f"Pour {periode_dite}, des créneaux sont disponibles "
            f"{liste}. Quel jour vous conviendrait ?",
            dates=[d.isoformat() for d in jours_libres],
        )

    def _rechercher(self):
        if not self.memoire.exam_id:
            return self._rep("EXAM_REQUIRED", "Quel examen souhaitez-vous effectuer ?")

        # La phrase utilise le nom exact, pas seulement "IRM du genou"
        # pour preserver les variantes speciales (en charge, haute resolution...).
        question = self.memoire.exam_name
        resultat = traiter_disponibilite_examen(
            question=question,
            entites=_entites_memoire(self.memoire),
            date=self.memoire.date,
            heure=self.memoire.time,
            limite=3,
        )
        examen = resultat.get("exam") or {}
        if examen.get("exam_id") != self.memoire.exam_id:
            self.creneaux_proposes.clear()
            return self._rep(
                "EXAM_MISMATCH",
                "Je ne peux pas vérifier cet examen sans ambiguïté. "
                "Veuillez préciser son intitulé exact.",
            )

        self.creneaux_proposes = list(resultat.get("slots") or [])
        if not self.creneaux_proposes:
            if self.memoire.date and resultat["status"] in {"NO_SLOTS", "NOT_FOUND", "BOOKED", "RESOURCE_CONFLICT", "PAST_DATETIME"}:
                return self._rep(
                    "NO_SLOTS_ON_DATE",
                    f"Je n'ai pas trouvé de créneau disponible pour "
                    f"le {_date_orale(self.memoire.date)}. "
                    "Souhaitez-vous essayer une autre date ou connaître "
                    "les prochaines disponibilités ?",
                )
            return self._rep(resultat["status"], resultat["answer"])
        # Les identifiants SQLite restent dans les objets, mais pas dans l'audio.
        dates = {slot["slot_date"] for slot in self.creneaux_proposes}
        meme_date = len(dates) == 1
        if meme_date:
            horaires = [_heure_orale(s["slot_time"]) for s in self.creneaux_proposes]
            if len(horaires) == 1:
                choix = horaires[0]
            elif len(horaires) == 2:
                choix = f"{horaires[0]} ou {horaires[1]}"
            else:
                choix = ", ".join(horaires[:-1]) + f" ou {horaires[-1]}"
            phrase = (
                f"Pour votre examen, le {_date_orale(self.creneaux_proposes[0]['slot_date'])}, "
                f"je peux vous proposer {choix}. Quel horaire vous conviendrait ?"
            )
        else:
            options = [
                f"le {_date_orale(slot['slot_date'])} à {_heure_orale(slot['slot_time'])}"
                for slot in self.creneaux_proposes
            ]
            phrase = (
                "Pour votre examen, je peux vous proposer : "
                + "; ".join(options)
                + ". Quelle date et quel horaire vous conviendraient ?"
            )
        return self._rep("SLOTS_PROPOSED", phrase, slots=self.creneaux_proposes)

    def _confirmation_naturelle(self):
        # Met à jour l'état avant de générer une phrase adaptée au TTS.
        self.memoire.request_booking_confirmation()
        nom = (self.memoire.patient_name or "").strip().rstrip(". ")
        return (
            f"Très bien. Je récapitule : {self.memoire.exam_name}, "
            f"le {_date_orale(self.memoire.date)} à {_heure_orale(self.memoire.time)}, "
            f"{_au_nom(nom)}. "
            "Vous confirmez cette demande ?"
        )

    def repondre(self, texte):
        if not isinstance(texte, str) or not texte.strip():
            return self._rep("EMPTY", "Pouvez-vous préciser votre demande ?")
        texte = texte.strip()
        etat_avant = self.memoire.booking_state

        from src.agent.conversation_v3 import correction_context, keyboard_name_request, name_retry
        if etat_avant == "SLOT_SELECTED" and name_retry(texte):
            return self._rep("PATIENT_NAME_REQUIRED", "Redonnez-moi votre nom et prénom, ou saisissez-les au clavier.")
        if correction_context(texte, self):
            from src.agent.corrections_v7 import handle_correction
            return handle_correction(self, texte)

        # MEDCALL_COMMON_CONFIRMATION_V1
        from src.agent.confirmation import decision_confirmation

        contexte = (
            "booking" if etat_avant == "AWAITING_CONFIRMATION"
            else "exam"
        )

        decision = decision_confirmation(texte, contexte)


        if etat_avant == "CONFIRMED":
            return self._rep(
                "ALREADY_CONFIRMED",
                "Ce rendez-vous est déjà enregistré. "
                "Pour une nouvelle demande, commencez une nouvelle conversation.",
            )

        # Confirmation finale : ne jamais classifier un "oui" isole en booking.
        if etat_avant == "AWAITING_CONFIRMATION":
            # Si le patient change directement d'heure, le programme ne doit
            # pas lui redemander de choisir l'heure qu'il vient d'indiquer.
            # On lit les creneaux libres de la DATE DEJA CHOISIE depuis SQLite.
            t = _normaliser(texte)
            changement_horaire = bool(re.search(
                r"\b(?:finalement|plutot|prefere|prefererais|changer|modifier|decaler)\b", t
            ))
            heure_demandee = _extraire_heure_demandee(texte)
            nouvelle_date = _date_preferee(texte)
            if (changement_horaire and heure_demandee and nouvelle_date is None
                    and not _hesitation(texte) and not _non(texte)):
                ancienne_date = self.memoire.date
                nom_patient = self.memoire.patient_name
                if not ancienne_date or not self.memoire.exam_id:
                    return self._rep(
                        "DATE_PREFERENCE_REQUIRED",
                        "Pour quelle date souhaitez-vous cet horaire ?",
                    )
                # Aucune supposition : seuls les creneaux LIBRES fournis par
                # SQLite peuvent etre selectionnes. La verification atomique
                # de booking.py reste necessaire en mode reservation reelle.
                libres = rechercher_creneaux_par_date(
                    self.memoire.exam_id, ancienne_date, limite=500
                ) or []
                correspondants = [
                    slot for slot in libres
                    if str(slot.get("slot_time", ""))[:5] == heure_demandee
                    and str(slot.get("slot_date", "")) == ancienne_date
                ]
                if not correspondants:
                    return self._rep(
                        "SLOT_UNAVAILABLE",
                        f"Je suis désolé, {_heure_orale(heure_demandee)} "
                        "n'est pas disponible pour cette date. "
                        "Souhaitez-vous un autre horaire ?",
                    )
                choisi = correspondants[0]
                controle = verifier_disponibilite(
                    self.memoire.exam_id, ancienne_date, heure_demandee
                )
                slot_controle = controle.get("slot") or {}
                if not (controle.get("available") is True
                        and slot_controle.get("slot_id") == choisi.get("slot_id")):
                    return self._rep(
                        "SLOT_UNAVAILABLE",
                        "Ce créneau n'est plus disponible. "
                        "Souhaitez-vous un autre horaire ?",
                    )
                self.memoire._invalider_creneau()
                self.memoire.select_slot(
                    choisi["slot_id"], choisi["slot_date"], choisi["slot_time"]
                )
                if nom_patient:
                    self.memoire.set_patient_name(nom_patient)
                self.creneaux_proposes = [choisi]
                if not self.memoire.patient_name:
                    return self._rep(
                        "PATIENT_NAME_REQUIRED",
                        "Puis-je avoir votre nom et prénom ? Vous pouvez aussi les saisir au clavier.",
                    )
                confirmation = self._confirmation_naturelle()
                return self._rep(
                    "AWAITING_CONFIRMATION",
                    f"Bien sûr, {_heure_orale(heure_demandee)} est disponible. "
                    "Je modifie votre demande. " + confirmation,
                )
            if _hesitation(texte):
                return self._rep(
                    "CONFIRMATION_PENDING",
                    "Bien sûr, prenez votre temps. Souhaitez-vous confirmer "
                    "ce rendez-vous, modifier la date ou annuler votre demande ?",
                )
            if _non(texte):
                from src.agent.conversation_v3 import new_booking_abandon
                if not new_booking_abandon(texte):
                    from src.agent.corrections_v7 import handle_correction
                    return handle_correction(self, texte)
                self.memoire.cancel_pending_booking()
                self.creneaux_proposes.clear()
                return self._rep("CANCELLED", "D'accord, votre demande de réservation est annulée.")
            if decision == "YES" and not _hesitation(texte):
                self.memoire.update(texte)
                donnees = self.memoire.get_booking_request()
                if not self.allow_booking:
                    return self._rep(
                        "SIMULATED_CONFIRMATION",
                        "Merci, j'ai bien pris en compte votre choix pour la démonstration. "
                        "Il s'agit d'une simulation : votre rendez-vous n'est pas "
                        "encore enregistré dans le calendrier.",
                        request=donnees,
                    )
                if self.booking_function is None:
                    return self._rep(
                        "BOOKING_NOT_CONFIGURED",
                        "L'ecriture SQLite n'est pas configuree.",
                    )
                # Re-verification : l'examen / l'horaire doivent toujours
                # etre identiques au creneau propose. booking.py gere aussi
                # les conflits de ressources dans une transaction atomique.
                controle = verifier_disponibilite(
                    donnees["exam_id"], donnees["date"], donnees["time"]
                )
                slot = controle.get("slot") or {}
                if not controle.get("available") or slot.get("slot_id") != donnees["slot_id"]:
                    self.memoire.cancel_pending_booking()
                    self.creneaux_proposes.clear()
                    return self._rep(
                        "SLOT_UNAVAILABLE",
                        "Ce créneau n'est plus disponible. "
                        "Veuillez demander de nouveaux horaires.",
                    )
                reservation = self.booking_function(
                    donnees["slot_id"], donnees["patient_name"]
                )
                if reservation.get("success"):
                    if reservation.get("exam_id") != donnees["exam_id"]:
                        raise RuntimeError("Reservation incoherente : exam_id inattendu")
                    self.memoire.mark_booking_confirmed(reservation["appointment_id"])
                    return self._rep(
                        "CONFIRMED",
                        f"Votre rendez-vous pour {self.memoire.exam_name} est confirmé "
                        f"pour le {_date_orale(self.memoire.date)} à "
                        f"{_heure_orale(self.memoire.time)}, {_au_nom(self.memoire.patient_name)}. "
                        f"Votre numéro de réservation est {reservation['appointment_id']}.",
                        appointment_id=reservation["appointment_id"],
                    )
                self.memoire.cancel_pending_booking()
                self.creneaux_proposes.clear()
                return self._rep(
                    reservation.get("status", "BOOKING_FAILED"),
                    reservation.get("message", "Reservation impossible."),
                )
            # Une demande de semaine annule la sélection précédente.
            semaine = _periode_semaine(texte)
            if semaine:
                self.memoire._invalider_creneau()
                return self._rechercher_semaine(semaine)
            # Un changement de date/heure annule la confirmation précédente.
            date_modifiee = _date_preferee(texte)
            if date_modifiee is not None:
                self.memoire._invalider_creneau()
                self.memoire.date = date_modifiee
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rechercher()
            if _demande_autre_date(texte):
                self.memoire._invalider_creneau()
                self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rep("DATE_PREFERENCE_REQUIRED", "Quelle autre date préférez-vous ?")
            # Un changement de date/heure doit invalider la confirmation.
            self.memoire.update(texte)
            if self.memoire.booking_state == "AWAITING_CONFIRMATION":
                return self._rep(
                    "CONFIRMATION_REQUIRED",
                    "Souhaitez-vous confirmer, corriger une information ou abandonner cette demande ?",
                )
            self.creneaux_proposes.clear()
            return self._rechercher()

        # Confirmation de l'examen avant recherche de creneau.
        if etat_avant == "EXAM_TO_CONFIRM":
            if _hesitation(texte):
                return self._rep(
                    "EXAM_CONFIRMATION_REQUIRED",
                    "Je comprends. Prenez votre temps. Pour continuer, "
                    "pouvez-vous confirmer l'examen souhaité ?",
                )
            if decision == "YES" or _oui(texte):
                self.memoire.update(texte)
                self.memoire.confirm_exam()
                if not self.memoire.date:
                    return self._rep(
                        "DATE_PREFERENCE_REQUIRED",
                        "Avez-vous une date en tête ou souhaitez-vous connaître nos prochaines disponibilités ?",
                    )
                return self._rechercher()
            if _non(texte):
                self.memoire.update(texte)
                self.memoire.reset_booking()
                self.creneaux_proposes.clear()
                return self._rep("EXAM_REJECTED", "Quel examen souhaitez-vous effectuer à la place ?")
            # Ne pas relancer _identifier : l'examen a déjà été identifié.
            # Une réponse ambiguë ne vaut jamais confirmation.
            return self._rep(
                "EXAM_CONFIRMATION_REQUIRED",
                f"Pour être sûr de bien comprendre, confirmez-vous "
                f"l'examen {self.memoire.exam_name} ? Vous pouvez répondre oui ou non.",
            )

        # Refus ou abandon possible même AVANT la confirmation finale.
        if etat_avant in {"EXAM_CONFIRMED", "SLOT_SELECTED"} and _hesitation(texte):
            return self._rep(
                "REQUEST_PENDING",
                "Bien sûr, prenez votre temps. Je n'ai rien réservé. "
                "Souhaitez-vous continuer, changer de date ou arrêter cette demande ?",
            )
        if etat_avant in {"EXAM_CONFIRMED", "SLOT_SELECTED"} and _non(texte):
            self.memoire.update(texte)
            self.memoire.reset_booking()
            self.creneaux_proposes.clear()
            return self._rep(
                "CANCELLED",
                "D'accord, j'annule cette demande. Aucun rendez-vous n'a été enregistré. "
                "Si vous le souhaitez, je peux vous aider pour une autre demande.",
            )

        # Gestion du choix de date, même si aucun créneau n'a encore été proposé.
        # N'invente pas d'horaires : _rechercher lit le vrai calendrier SQLite.
        if etat_avant == "EXAM_CONFIRMED":
            t_date = _normaliser(texte)
            if re.search(r"\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) prochain\b", t_date):
                return self._rep(
                    "DATE_CLARIFICATION_REQUIRED",
                    "Pour éviter toute erreur de date, pouvez-vous préciser "
                    "le jour et le numéro du mois souhaités ?",
                )
            semaine = _periode_semaine(texte)
            if semaine:
                return self._rechercher_semaine(semaine)

            if _sans_preference(texte):
                self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rechercher()

            if _demande_autre_date(texte):
                self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rep(
                    "DATE_PREFERENCE_REQUIRED",
                    "Bien sûr. Quelle autre date vous conviendrait ? "
                    "Vous pouvez aussi me demander les prochaines disponibilités.",
                )

            date_souhaitee = _date_preferee(texte)
            if date_souhaitee:
                # Une date différente invalide les anciens choix.
                if date_souhaitee != self.memoire.date:
                    self.memoire._invalider_creneau()
                    self.memoire.time = None
                self.memoire.date = date_souhaitee
                self.creneaux_proposes.clear()
                if date_souhaitee < datetime.now(ZoneInfo("Africa/Tunis")).date().isoformat():
                    self.memoire.date = None
                    return self._rep(
                        "PAST_DATE",
                        "Cette date est déjà passée. Quelle autre date préférez-vous ?",
                    )
                # Si le patient indique déjà l'heure avec sa date, rechercher
                # uniquement ce créneau dans SQLite et ne pas redemander l'heure.
                heure_souhaitee = _extraire_heure_demandee(texte)
                if heure_souhaitee:
                    controle = verifier_disponibilite(
                        self.memoire.exam_id, date_souhaitee, heure_souhaitee
                    )
                    slot = controle.get("slot") or {}
                    if controle.get("available") is True and slot.get("slot_id"):
                        self.memoire.select_slot(
                            slot["slot_id"], slot["slot_date"], slot["slot_time"]
                        )
                        self.creneaux_proposes = [slot]
                        return self._rep(
                            "PATIENT_NAME_REQUIRED",
                            f"Le {_date_orale(date_souhaitee)} à "
                            f"{_heure_orale(heure_souhaitee)} est disponible. "
                            "Puis-je avoir votre nom et prénom ? Vous pouvez aussi les saisir au clavier.",
                        )
                    # Aucune réservation sur un créneau indisponible :
                    # proposer les véritables alternatives de la même date.
                    resultat = self._rechercher()
                    return self._rep(
                        resultat["status"],
                        f"{_heure_orale(heure_souhaitee)} n'est pas disponible. "
                        + resultat["answer"],
                    )
                return self._rechercher()

        # Une selection parmi les horaires effectivement proposes prime
        # sur l'extraction temporelle : "14 heures" est un choix, pas
        # une demande de nouvelle recherche.
        if etat_avant == "EXAM_CONFIRMED":
            choisi = _choisir_creneau(texte, self.creneaux_proposes)
            if choisi:
                self.memoire.update(texte)
                self.memoire.select_slot(
                    choisi["slot_id"], choisi["slot_date"], choisi["slot_time"]
                )
                return self._rep(
                    "PATIENT_NAME_REQUIRED",
                    "Puis-je avoir votre nom et prénom ? Vous pouvez aussi les saisir au clavier.",
                )

        # Un message contenant une nouvelle date/heure peut modifier
        # la demande avant toute selection de creneau.
        if etat_avant in {"EXAM_CONFIRMED", "SLOT_SELECTED"}:
            e = extraire_entites(texte)
            if any(e.get(c) is not None for c in ("date", "time", "modality", "anatomy", "laterality")):
                self.memoire.update(texte)
                self.creneaux_proposes.clear()
                if self.memoire.booking_state == "IDLE":
                    return self._identifier(texte)
                return self._rechercher()

        if etat_avant == "EXAM_CONFIRMED":
            # Examen accepte : heure ou numero propose.
            choisi = _choisir_creneau(texte, self.creneaux_proposes)
            if choisi:
                self.memoire.update(texte)
                self.memoire.select_slot(
                    choisi["slot_id"], choisi["slot_date"], choisi["slot_time"]
                )
                return self._rep(
                    "PATIENT_NAME_REQUIRED",
                    "Puis-je avoir votre nom et prénom ? Vous pouvez aussi les saisir au clavier.",
                )
            if not self.creneaux_proposes:
                self.memoire.update(texte)
                return self._rechercher()
            self.memoire.update(texte)
            return self._rep(
                "SLOT_CHOICE_REQUIRED",
                "Vous pouvez choisir un horaire en disant, par exemple, "
                "« celui de 14 heures », ou bien « le deuxième ». "
                "Vous pouvez aussi dire « annuler ».",
            )

        if etat_avant == "SLOT_SELECTED":
            semaine = _periode_semaine(texte)
            if semaine:
                self.memoire._invalider_creneau()
                return self._rechercher_semaine(semaine)
            date_modifiee = _date_preferee(texte)
            if date_modifiee is not None or _demande_autre_date(texte):
                self.memoire._invalider_creneau()
                self.memoire.date = date_modifiee
                self.memoire.time = None
                self.creneaux_proposes.clear()
                if date_modifiee is None:
                    return self._rep("DATE_PREFERENCE_REQUIRED", "Quelle autre date préférez-vous ?")
                return self._rechercher()
            self.memoire.update(texte)
            if self.memoire.booking_state != "SLOT_SELECTED":
                self.creneaux_proposes.clear()
                return self._rechercher()
            # Ne pas interpréter un nombre ou une affirmation comme un nom.
            # Nettoyer les préfixes courants de transcription : « nom de Sarah ».
            brut = _nom_reservation(texte)
            if brut is None:
                return self._rep(
                    "PATIENT_NAME_REQUIRED",
                    "Pouvez-vous indiquer votre prénom et votre nom, "
                    "sans numéro ni référence de test ?",
                )
            self.memoire.set_patient_name(brut)
            return self._rep(
                "AWAITING_CONFIRMATION",
                self._confirmation_naturelle(),
            )

        self.memoire.update(texte)
        return self._identifier(texte)

    def _identifier(self, question):
        resultat = rechercher_examen_par_entites(
            _entites_memoire(self.memoire), question=question
        )
        if resultat.get("status") != "PENDING_CONFIRMATION":
            return self._rep(
                resultat.get("status", "NEED_CLARIFICATION"),
                resultat.get("message", "Pouvez-vous préciser l'examen souhaité ?"),
            )
        examen = resultat["exam"]
        self.memoire.set_exam(examen["exam_id"], examen["nom_examen"])
        return self._rep(
            "EXAM_TO_CONFIRM",
            f"{self.memoire.exam_name}, c’est bien cela ?",
        )


if __name__ == "__main__":
    # Test sans ecriture : la liste des creneaux est reelle, la reservation non.
    agent = BookingDialogue()
    essais = [
        "Je voudrais une IRM du genou droit",
        "oui",
        "demain",
        "le deuxieme",
        "Patient Test",
        "oui je confirme",
    ]
    for phrase in essais:
        reponse = agent.repondre(phrase)
        print(f"\nPATIENT : {phrase}\nAGENT [{reponse['status']}] : {reponse['answer']}")

# MEDCALL_BOOKING_FLUIDITY_V2
