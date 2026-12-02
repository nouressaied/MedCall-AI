
"""Mémoire conversationnelle de MedCall-AI.

Fonctionnalités :
- Conservation des entités entre plusieurs tours.
- Normalisation des variantes de transcription médicale.
- Historique des phrases originales du patient.
- Conservation et modification de la date et de l'heure.
- Identification et confirmation de l'examen.
- Mémorisation du créneau SQLite sélectionné.
- Conservation du nom du patient.
- Gestion de la confirmation finale du rendez-vous.
- Invalidation du créneau lors d'un changement.
- Compatibilité avec les interfaces existantes.

IMPORTANT :
Ce module ne crée aucun rendez-vous dans SQLite.
La réservation est effectuée par booking.py uniquement
après confirmation explicite du patient.
"""

from dataclasses import dataclass, field
from typing import Optional
import re

from src.exams.entity_extractor import extraire_entites
from src.exams.datetime_extractor import extraire_date_heure


# ============================================================
# 1. NORMALISATION DU VOCABULAIRE MEDICAL
# ============================================================

def normaliser_texte_medical(texte: str) -> str:
    """
    Corrige certaines variantes connues de transcription.

    Exemple :
        écographie -> échographie

    Le texte original reste conservé dans l'historique.
    """

    if not isinstance(texte, str):
        return ""

    texte_corrige = texte.strip()

    if not texte_corrige:
        return ""

    variantes_echographie = (
        r"\b(?:"
        r"[eé]cographie"
        r"|[eé]co[\s-]+graphie"
        r"|[eé]chographie"
        r"|[eé]cho[\s-]+graphie"
        r")\b"
    )

    texte_corrige = re.sub(
        variantes_echographie,
        "échographie",
        texte_corrige,
        flags=re.IGNORECASE
    )

    texte_corrige = re.sub(
        r"\bradio[\s-]+graphie\b",
        "radiographie",
        texte_corrige,
        flags=re.IGNORECASE
    )

    texte_corrige = re.sub(
        r"\bscanneur\b",
        "scanner",
        texte_corrige,
        flags=re.IGNORECASE
    )

    texte_corrige = re.sub(
        r"\bi[\s.-]*r[\s.-]*m\b",
        "IRM",
        texte_corrige,
        flags=re.IGNORECASE
    )

    texte_corrige = re.sub(
        r"\s+",
        " ",
        texte_corrige
    ).strip()

    return texte_corrige


# ============================================================
# 2. MEMOIRE CONVERSATIONNELLE
# ============================================================

@dataclass
class ConversationMemory:

    language: str = "fr"

    intent: Optional[str] = None

    # Entités médicales
    modality: Optional[str] = None
    anatomy: Optional[str] = None
    laterality: Optional[str] = None

    # Date et heure
    date: Optional[str] = None
    time: Optional[str] = None

    # Examen reconnu par le matcher
    exam_id: Optional[str] = None
    exam_name: Optional[str] = None

    # Créneau sélectionné
    slot_id: Optional[int] = None

    # Patient
    patient_name: Optional[str] = None

    # États :
    # IDLE
    # EXAM_TO_CONFIRM
    # EXAM_CONFIRMED
    # SLOT_SELECTED
    # AWAITING_CONFIRMATION
    # CONFIRMED
    booking_state: str = "IDLE"

    # Réservation enregistrée dans SQLite
    appointment_id: Optional[int] = None

    # Historique conversationnel
    history: list = field(default_factory=list)

    # --------------------------------------------------------
    # INVALIDATION DU CRENEAU
    # --------------------------------------------------------

    def _invalider_creneau(self):
        """
        Invalide le créneau sélectionné.

        IMPORTANT :
        Un changement de date ou d'heure ne doit pas
        annuler la confirmation de l'examen.
        """

        examen_deja_confirme = self.booking_state in (
            "EXAM_CONFIRMED",
            "SLOT_SELECTED",
            "AWAITING_CONFIRMATION",
            "CONFIRMED"
        )

        self.slot_id = None
        self.appointment_id = None

        if not self.exam_id:
            self.booking_state = "IDLE"

        elif examen_deja_confirme:
            self.booking_state = "EXAM_CONFIRMED"

        else:
            self.booking_state = "EXAM_TO_CONFIRM"

    # --------------------------------------------------------
    # CHANGEMENT D'EXAMEN
    # --------------------------------------------------------

    def _invalider_examen(self):
        """
        Réinitialise l'identification de l'examen.

        Utilisé lorsque le patient change explicitement
        de modalité, d'anatomie ou de latéralité.
        """

        self.exam_id = None
        self.exam_name = None

        self.slot_id = None
        self.appointment_id = None

        self.booking_state = "IDLE"

    # --------------------------------------------------------
    # MISE A JOUR DE LA MEMOIRE
    # --------------------------------------------------------

    def update(self, texte, intent=None):
        """
        Met à jour uniquement les informations présentes
        dans le dernier message du patient.

        Les valeurs absentes restent mémorisées.

        Changement d'examen :
            ancienne identification invalidée.

        Changement de date ou d'heure :
            créneau invalidé, examen conservé.
        """

        if not isinstance(texte, str) or not texte.strip():
            return

        texte_original = texte.strip()

        texte_normalise = normaliser_texte_medical(
            texte_original
        )

        # Extraction médicale
        entites = extraire_entites(
            texte_normalise
        ) or {}

        # Extraction temporelle
        temporel = extraire_date_heure(
            texte_original
        ) or {}

        # Intention
        if intent is not None:
            self.intent = intent

        # --------------------------------------------
        # CHANGEMENT D'EXAMEN
        # --------------------------------------------

        changement_examen = False

        for champ in (
            "modality",
            "anatomy",
            "laterality"
        ):
            nouvelle_valeur = entites.get(champ)
            ancienne_valeur = getattr(self, champ)

            if (
                nouvelle_valeur is not None
                and ancienne_valeur is not None
                and nouvelle_valeur != ancienne_valeur
            ):
                changement_examen = True

        if changement_examen:
            self._invalider_examen()

        # --------------------------------------------
        # ENTITES MEDICALES
        # --------------------------------------------

        for champ in (
            "modality",
            "anatomy",
            "laterality"
        ):
            valeur = entites.get(champ)

            if valeur is not None:
                setattr(self, champ, valeur)

        # --------------------------------------------
        # DATE ET HEURE
        # --------------------------------------------

        nouvelle_date = (
            temporel.get("date")
            or entites.get("date")
        )

        nouvelle_heure = (
            temporel.get("time")
            or entites.get("time")
        )

        if nouvelle_date is not None:

            if nouvelle_date != self.date:

                # Nouvelle date sans heure :
                # ne pas conserver une ancienne heure.
                if nouvelle_heure is None:
                    self.time = None

                self._invalider_creneau()

            self.date = nouvelle_date

        if nouvelle_heure is not None:

            if nouvelle_heure != self.time:
                self._invalider_creneau()

            self.time = nouvelle_heure

        # --------------------------------------------
        # HISTORIQUE
        # --------------------------------------------

        self.history.append({
            "role": "patient",
            "text": texte_original
        })

    # --------------------------------------------------------
    # IDENTIFICATION DE L'EXAMEN
    # --------------------------------------------------------

    def set_exam(self, exam_id, exam_name):
        """
        Mémorise un examen identifié par matcher.py.

        La correspondance doit déjà avoir été contrôlée
        par le matcher.
        """

        if not exam_id or not exam_name:
            raise ValueError(
                "Identifiant et nom d'examen obligatoires."
            )

        exam_id = str(exam_id)
        exam_name = str(exam_name)

        if self.exam_id != exam_id:
            self._invalider_examen()

            self.exam_id = exam_id
            self.exam_name = exam_name

            self.booking_state = "EXAM_TO_CONFIRM"

        else:
            self.exam_name = exam_name

            if self.booking_state == "IDLE":
                self.booking_state = "EXAM_TO_CONFIRM"

    # --------------------------------------------------------
    # CONFIRMATION DE L'EXAMEN
    # --------------------------------------------------------

    def confirm_exam(self):
        """
        Confirme uniquement l'identification de l'examen.

        Ce n'est PAS une réservation.
        """

        if not self.exam_id:
            raise ValueError(
                "Aucun examen à confirmer."
            )

        if self.booking_state != "EXAM_TO_CONFIRM":
            raise ValueError(
                "L'examen n'attend pas de confirmation."
            )

        self.booking_state = "EXAM_CONFIRMED"

    # --------------------------------------------------------
    # SELECTION DU CRENEAU
    # --------------------------------------------------------

    def select_slot(self, slot_id, date, heure):
        """
        Mémorise un créneau identifié dans SQLite.

        Le routeur doit impérativement vérifier :
        - l'identifiant du créneau ;
        - l'examen correspondant ;
        - la date et l'heure ;
        - la disponibilité des ressources.

        Cette fonction ne vérifie pas SQLite.
        """

        if not self.exam_id:
            raise ValueError(
                "L'examen doit être identifié."
            )

        if self.booking_state not in (
            "EXAM_CONFIRMED",
            "SLOT_SELECTED",
            "AWAITING_CONFIRMATION"
        ):
            raise ValueError(
                "L'examen doit d'abord être confirmé."
            )

        try:
            identifiant = int(slot_id)

            if identifiant <= 0:
                raise ValueError

        except (TypeError, ValueError):
            raise ValueError(
                "Identifiant de créneau invalide."
            )

        if not date or not heure:
            raise ValueError(
                "Date et heure du créneau obligatoires."
            )

        self.slot_id = identifiant
        self.date = date
        self.time = heure

        self.appointment_id = None
        self.booking_state = "SLOT_SELECTED"

    # --------------------------------------------------------
    # NOM DU PATIENT
    # --------------------------------------------------------

    def set_patient_name(self, nom):
        """
        Mémorise le nom du patient.

        Si le nom change pendant une confirmation,
        il faut demander une nouvelle confirmation.
        """

        if not isinstance(nom, str) or not nom.strip():
            raise ValueError(
                "Le nom du patient est obligatoire."
            )

        nouveau_nom = nom.strip()

        if (
            self.patient_name != nouveau_nom
            and self.booking_state == "AWAITING_CONFIRMATION"
        ):
            self.booking_state = "SLOT_SELECTED"

        self.patient_name = nouveau_nom

    # --------------------------------------------------------
    # DEMANDE DE CONFIRMATION FINALE
    # --------------------------------------------------------

    def request_booking_confirmation(self):
        """
        Prépare la confirmation du rendez-vous.

        Aucun enregistrement SQLite n'est effectué.
        """

        if self.booking_state != "SLOT_SELECTED":
            raise ValueError(
                "Aucun créneau sélectionné."
            )

        if not all((
            self.exam_id,
            self.slot_id,
            self.date,
            self.time,
            self.patient_name
        )):
            raise ValueError(
                "Informations de réservation incomplètes."
            )

        self.booking_state = "AWAITING_CONFIRMATION"

        return (
            f"Vous souhaitez réserver {self.exam_name}, "
            f"le {self.date} à {self.time}, "
            f"au nom de {self.patient_name}. "
            "Confirmez-vous cette réservation ?"
        )

    # --------------------------------------------------------
    # DONNEES POUR LE MOTEUR DE RESERVATION
    # --------------------------------------------------------

    def get_booking_request(self):
        """
        Prépare les données à transmettre à booking.py.

        À utiliser seulement après avoir reçu une
        confirmation explicite du patient.

        Cette méthode ne réserve rien.
        """

        if self.booking_state != "AWAITING_CONFIRMATION":
            raise ValueError(
                "La confirmation finale n'a pas été demandée."
            )

        return {
            "exam_id": self.exam_id,
            "slot_id": self.slot_id,
            "patient_name": self.patient_name,
            "date": self.date,
            "time": self.time
        }

    # --------------------------------------------------------
    # RESERVATION CONFIRMEE
    # --------------------------------------------------------

    def mark_booking_confirmed(self, appointment_id):
        """
        À appeler uniquement après la réussite de
        reserver_creneau() dans booking.py.

        Ne crée aucun rendez-vous.
        """

        if self.booking_state != "AWAITING_CONFIRMATION":
            raise ValueError(
                "Aucune réservation en attente."
            )

        try:
            appointment_id = int(appointment_id)

            if appointment_id <= 0:
                raise ValueError

        except (TypeError, ValueError):
            raise ValueError(
                "Identifiant de rendez-vous invalide."
            )

        self.appointment_id = appointment_id
        self.booking_state = "CONFIRMED"

    # --------------------------------------------------------
    # ANNULATION D'UNE DEMANDE NON CONFIRMEE
    # --------------------------------------------------------

    def cancel_pending_booking(self):
        """
        Annule la sélection en cours.

        Ne supprime aucun rendez-vous SQLite.
        """

        if self.booking_state == "CONFIRMED":
            raise ValueError(
                "Un rendez-vous enregistré doit être annulé "
                "par le module SQLite approprié."
            )

        self.slot_id = None
        self.appointment_id = None

        self.booking_state = (
            "EXAM_CONFIRMED"
            if self.exam_id
            else "IDLE"
        )

    # --------------------------------------------------------
    # REINITIALISATION
    # --------------------------------------------------------

    def reset_booking(self):
        """
        Réinitialise les données de réservation.

        L'historique conversationnel est conservé.
        Aucun rendez-vous SQLite n'est supprimé.
        """

        self.modality = None
        self.anatomy = None
        self.laterality = None

        self.date = None
        self.time = None

        self.exam_id = None
        self.exam_name = None

        self.slot_id = None
        self.patient_name = None

        self.appointment_id = None

        self.booking_state = "IDLE"

    # --------------------------------------------------------
    # CHAMPS MANQUANTS
    # --------------------------------------------------------

    def get_missing_fields(self):
        """
        Compatible avec l'ancienne interface.

        Retourne les entités absentes.
        """

        champs = (
            "modality",
            "anatomy",
            "date",
            "time"
        )

        return [
            champ
            for champ in champs
            if getattr(self, champ) is None
        ]

    # --------------------------------------------------------
    # PROCHAINE QUESTION
    # --------------------------------------------------------

    def get_next_question(self):

        if not self.modality:
            return (
                "Quel type d'examen "
                "souhaitez-vous effectuer ?"
            )

        if not self.anatomy:
            return (
                "Quelle région anatomique "
                "est concernée ?"
            )

        if not self.exam_id:
            return (
                "Je vais identifier précisément "
                "votre examen."
            )

        if self.booking_state == "EXAM_TO_CONFIRM":
            return (
                f"J'ai identifié {self.exam_name}. "
                "Est-ce bien cet examen ?"
            )

        if self.booking_state == "CONFIRMED":
            return (
                "Votre rendez-vous a été enregistré."
            )

        if not self.date:
            return (
                "Avez-vous une date en tête, "
                "ou préférez-vous les prochains "
                "créneaux disponibles ?"
            )

        if not self.time:
            return (
                "Je vais rechercher les horaires "
                "disponibles à cette date."
            )

        if not self.slot_id:
            return (
                "Je vais vérifier la disponibilité "
                "de votre créneau."
            )

        if not self.patient_name:
            return (
                "À quel nom souhaitez-vous "
                "effectuer la réservation ?"
            )

        if self.booking_state == "AWAITING_CONFIRMATION":
            return (
                "Confirmez-vous cette réservation ?"
            )

        return (
            "Souhaitez-vous confirmer "
            "ce rendez-vous ?"
        )

    # --------------------------------------------------------
    # RESUME DE LA CONVERSATION
    # --------------------------------------------------------

    def get_summary(self):

        return {
            "intent": self.intent,
            "language": self.language,

            "entities": {
                champ: getattr(self, champ)
                for champ in (
                    "modality",
                    "anatomy",
                    "laterality",
                    "date",
                    "time"
                )
            },

            "exam_id": self.exam_id,
            "exam_name": self.exam_name,

            "slot_id": self.slot_id,
            "patient_name": self.patient_name,

            "booking_state": self.booking_state,
            "appointment_id": self.appointment_id,

            "missing_fields": self.get_missing_fields(),
            "history": self.history
        }


# ============================================================
# 3. TESTS LOCAUX
# ============================================================

if __name__ == "__main__":

    import json

    print("\n=== TEST MEMOIRE MEDCALL-AI ===")

    memoire = ConversationMemory(
        intent="BOOK_APPOINTMENT"
    )

    # 1. Demande initiale
    memoire.update(
        "Je voudrais une IRM du genou droit."
    )

    # 2. Examen identifié par le matcher
    memoire.set_exam(
        "EX001",
        "IRM du genou droit"
    )

    print("\n1. Examen identifié :")
    print(memoire.get_next_question())

    # 3. Le patient confirme l'examen
    memoire.confirm_exam()

    # 4. Le patient précise la date et l'heure
    memoire.update(
        "Le 20 novembre 2026 à 9 heures."
    )

    print("\n2. Après précision de la date :")
    print(
        "Etat :",
        memoire.booking_state
    )

    # L'identifiant ci-dessous est utilisé uniquement
    # pour tester la mémoire.
    # Aucune réservation dans SQLite.
    memoire.select_slot(
        slot_id=737,
        date="2026-11-20",
        heure="09:00"
    )

    # 5. Nom du patient
    memoire.set_patient_name(
        "Patient Test"
    )

    # 6. Préparation de la confirmation finale
    print("\n3. Confirmation demandée :")
    print(
        memoire.request_booking_confirmation()
    )

    # 7. Afficher la demande
    print("\n4. Demande préparée :")
    print(
        json.dumps(
            memoire.get_booking_request(),
            ensure_ascii=False,
            indent=2
        )
    )

    # 8. Vérifier l'état
    print("\n5. Résumé :")
    print(
        json.dumps(
            memoire.get_summary(),
            ensure_ascii=False,
            indent=2
        )
    )

    assert (
        memoire.booking_state
        == "AWAITING_CONFIRMATION"
    )

    # 9. Vérifier le changement d'heure
    memoire.update(
        "Finalement à 11 heures."
    )

    assert memoire.exam_id == "EX001"
    assert memoire.slot_id is None
    assert memoire.booking_state == "EXAM_CONFIRMED"

    print("\n6. Changement d'heure : OK")
    print("Examen conservé :", memoire.exam_id)
    print("Créneau invalidé :", memoire.slot_id)
    print("État :", memoire.booking_state)

    print("\nTOUS LES TESTS MEMOIRE SONT REUSSIS")
    print("Aucune modification SQLite.")
