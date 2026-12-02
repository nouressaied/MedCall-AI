"""Test de réservation conversationnelle dans une copie temporaire de SQLite.

Exécuter depuis la racine de MedCall-AI :
    python -m scripts.test_booking_dialogue_isolated

Aucune réservation ne doit être écrite dans data/database/medcall.db.
"""

import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from src.agent.booking_dialogue import BookingDialogue
from src.storage import booking

ROOT = Path(__file__).resolve().parents[1]
DB_PRINCIPALE = ROOT / "data" / "database" / "medcall.db"


def connexion_copie(chemin):
    conn = sqlite3.connect(str(chemin), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def compteur_rdv(chemin):
    conn = connexion_copie(chemin)
    try:
        return conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    finally:
        conn.close()


def main():
    if not DB_PRINCIPALE.is_file():
        raise FileNotFoundError(f"Base introuvable : {DB_PRINCIPALE}")

    avant_principal = compteur_rdv(DB_PRINCIPALE)

    with tempfile.TemporaryDirectory(prefix="medcall_dialogue_test_") as tmp:
        chemin_copie = Path(tmp) / "medcall_test.db"

        source = connexion_copie(DB_PRINCIPALE)
        destination = connexion_copie(chemin_copie)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

        avant_copie = compteur_rdv(chemin_copie)
        assert avant_copie == avant_principal

        # Seul booking.py écrira, et uniquement dans la copie.
        with patch.object(
            booking,
            "get_connection",
            side_effect=lambda: connexion_copie(chemin_copie),
        ):
            agent = BookingDialogue(
                allow_booking=True,
                booking_function=booking.reserver_creneau,
            )
            phrases = [
                "Je voudrais une IRM du genou droit",
                "oui",
                "le premier",
                "le premier",
                "Patient Test",
                "oui je confirme",
            ]
            resultats = []
            for phrase in phrases:
                rep = agent.repondre(phrase)
                resultats.append(rep)
                print(f"\nPATIENT : {phrase}")
                print(f"AGENT [{rep['status']}] : {rep['answer']}")

            assert [r["status"] for r in resultats] == [
                "EXAM_TO_CONFIRM",
                "DATE_PREFERENCE_REQUIRED",
                "SLOTS_PROPOSED",
                "PATIENT_NAME_REQUIRED",
                "AWAITING_CONFIRMATION",
                "CONFIRMED",
            ], "Le parcours conversationnel n'a pas abouti."

            rdv_id = resultats[-1]["appointment_id"]
            slot_id = resultats[-1]["slot_id"]
            assert agent.memoire.booking_state == "CONFIRMED"
            assert agent.memoire.exam_id == "EX001"

            # Un deuxième « oui » ne crée pas de nouveau rendez-vous.
            doublon = agent.repondre("oui je confirme")
            assert doublon["status"] == "ALREADY_CONFIRMED"

        apres_copie = compteur_rdv(chemin_copie)
        assert apres_copie == avant_copie + 1

        verification = connexion_copie(chemin_copie)
        try:
            rdv = verification.execute(
                "SELECT appointment_id, slot_id, patient_name "
                "FROM appointments WHERE appointment_id = ?",
                (rdv_id,),
            ).fetchone()
            statut = verification.execute(
                "SELECT status, exam_id FROM slots WHERE slot_id = ?",
                (slot_id,),
            ).fetchone()
            nb_ressources = verification.execute(
                "SELECT COUNT(*) FROM appointment_resources "
                "WHERE appointment_id = ?",
                (rdv_id,),
            ).fetchone()[0]
            assert rdv is not None
            assert rdv["slot_id"] == slot_id
            assert rdv["patient_name"] == "Patient Test"
            assert statut["status"] == "BOOKED"
            assert statut["exam_id"] == "EX001"
            assert nb_ressources == 1
        finally:
            verification.close()

        print("\nRéservations dans la copie :", avant_copie, "->", apres_copie)
        print("Rendez-vous créé dans la copie :", rdv_id)
        print("Créneau réservé dans la copie :", slot_id)
        print("Ressources associées :", nb_ressources)

    apres_principal = compteur_rdv(DB_PRINCIPALE)
    assert apres_principal == avant_principal, (
        "ALERTE : le compteur de la base principale a changé. "
        "Arrêtez les tests et vérifiez la configuration."
    )
    print("Rendez-vous dans la base principale :", avant_principal, "->", apres_principal)
    print("\nTOUS LES TESTS ONT REUSSI — BASE PRINCIPALE INCHANGEE")


if __name__ == "__main__":
    main()
