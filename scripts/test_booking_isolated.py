
"""MedCall-AI — Test isolé du moteur de réservation.

Tests :
1. Première réservation acceptée.
2. Double réservation du même créneau refusée.
3. Réservation d'une autre IRM utilisant les mêmes ressources refusée.
4. Vérification de la persistance du rendez-vous dans SQLite.

Tous les tests s'effectuent sur une copie temporaire.
La base principale n'est jamais modifiée.
"""

import sqlite3
import tempfile
from pathlib import Path

import src.storage.booking as booking

from src.storage.database import get_connection
from src.storage.resources import verifier_ressources


def creer_copie_sqlite(chemin):
    """Copie la base principale et ferme toutes les connexions."""

    source = None
    destination = None

    try:
        source = get_connection()
        destination = sqlite3.connect(str(chemin))

        source.backup(destination)

    finally:
        if destination is not None:
            destination.close()

        if source is not None:
            source.close()


def creer_connexion_test(chemin):
    """Connexion SQLite exclusivement sur la copie temporaire."""

    conn = sqlite3.connect(
        str(chemin),
        timeout=30
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def trouver_creneaux_compatibles(conn):
    """
    Recherche deux créneaux :
    - EX001 : IRM du genou droit
    - EX093 : IRM du rachis dorsal

    Les deux doivent être initialement disponibles
    et utiliser une ressource commune.
    """

    candidats = conn.execute(
        """
        SELECT
            a.slot_id AS slot_a,
            b.slot_id AS slot_b,
            a.slot_date,
            a.slot_time
        FROM slots a
        JOIN slots b
          ON a.slot_date = b.slot_date
         AND a.slot_time = b.slot_time
        WHERE a.exam_id = 'EX001'
          AND b.exam_id = 'EX093'
          AND a.status = 'AVAILABLE'
          AND b.status = 'AVAILABLE'
        ORDER BY
            a.slot_date,
            a.slot_time
        """
    ).fetchall()

    for candidat in candidats:

        slot_a = {
            "exam_id": "EX001",
            "slot_date": candidat["slot_date"],
            "slot_time": candidat["slot_time"]
        }

        slot_b = {
            "exam_id": "EX093",
            "slot_date": candidat["slot_date"],
            "slot_time": candidat["slot_time"]
        }

        resultat_a = verifier_ressources(
            conn,
            slot_a
        )

        resultat_b = verifier_ressources(
            conn,
            slot_b
        )

        if not (
            resultat_a["available"]
            and resultat_b["available"]
        ):
            continue

        ressources_a = resultat_a["resources"]
        ressources_b = resultat_b["resources"]

        meme_appareil = (
            ressources_a["equipment_id"]
            == ressources_b["equipment_id"]
        )

        meme_salle = (
            ressources_a["room_id"]
            == ressources_b["room_id"]
        )

        if meme_appareil or meme_salle:
            return dict(candidat)

    return None


def main():

    print("\n" + "=" * 65)
    print("MEDCALL-AI — TEST ISOLÉ DES RÉSERVATIONS")
    print("=" * 65)

    # Le dossier et la base seront supprimés
    # automatiquement après fermeture des connexions.
    with tempfile.TemporaryDirectory(
        prefix="medcall_booking_test_"
    ) as dossier:

        chemin = Path(dossier) / "medcall_test.db"

        # 1. Copier SQLite.
        creer_copie_sqlite(chemin)

        # 2. Rediriger booking vers la copie.
        connexion_originale = booking.get_connection

        booking.get_connection = (
            lambda: creer_connexion_test(chemin)
        )

        try:

            # 3. Lire la situation initiale.
            conn = creer_connexion_test(chemin)

            try:
                rdvs_avant = conn.execute(
                    "SELECT COUNT(*) FROM appointments"
                ).fetchone()[0]

                choix = trouver_creneaux_compatibles(
                    conn
                )

            finally:
                conn.close()

            if choix is None:
                print(
                    "\nTEST NON EXÉCUTÉ : "
                    "aucun couple de créneaux "
                    "compatibles trouvé."
                )
                return

            print("\n=== CRÉNEAU DE TEST ===")
            print("Date :", choix["slot_date"])
            print("Heure :", choix["slot_time"])
            print("EX001 slot_id :", choix["slot_a"])
            print("EX093 slot_id :", choix["slot_b"])

            print(
                "\nRendez-vous initiaux :",
                rdvs_avant
            )

            # =================================================
            # TEST 1 : PREMIÈRE RÉSERVATION
            # =================================================

            premier = booking.reserver_creneau(
                choix["slot_a"],
                "Patient Test A"
            )

            print("\n=== TEST 1 ===")
            print(
                "Première réservation :",
                premier["status"]
            )

            # =================================================
            # TEST 2 : DOUBLE RÉSERVATION
            # =================================================

            doublon = booking.reserver_creneau(
                choix["slot_a"],
                "Patient Test B"
            )

            print("\n=== TEST 2 ===")
            print(
                "Même créneau :",
                doublon["status"]
            )

            # =================================================
            # TEST 3 : CONFLIT DE RESSOURCES
            # =================================================

            conflit = booking.reserver_creneau(
                choix["slot_b"],
                "Patient Test C"
            )

            print("\n=== TEST 3 ===")
            print(
                "Autre IRM au même horaire :",
                conflit["status"]
            )

            # =================================================
            # TEST 4 : PERSISTANCE SQLITE
            # =================================================

            conn = creer_connexion_test(chemin)

            try:

                rdvs_apres = conn.execute(
                    "SELECT COUNT(*) FROM appointments"
                ).fetchone()[0]

                statut_a = conn.execute(
                    """
                    SELECT status
                    FROM slots
                    WHERE slot_id = ?
                    """,
                    (choix["slot_a"],)
                ).fetchone()["status"]

                statut_b = conn.execute(
                    """
                    SELECT status
                    FROM slots
                    WHERE slot_id = ?
                    """,
                    (choix["slot_b"],)
                ).fetchone()["status"]

                ressources_enregistrees = conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM appointment_resources
                    WHERE appointment_id = ?
                    """,
                    (
                        premier.get(
                            "appointment_id", -1
                        ),
                    )
                ).fetchone()[0]

            finally:
                conn.close()

            print("\n=== TEST 4 ===")
            print(
                "Rendez-vous dans la copie :",
                rdvs_avant,
                "->",
                rdvs_apres
            )

            print("Statut EX001 :", statut_a)
            print("Statut EX093 :", statut_b)

            print(
                "Ressources enregistrées :",
                ressources_enregistrees
            )

            # =================================================
            # VALIDATIONS FINALES
            # =================================================

            assert premier["success"] is True, (
                "La première réservation doit réussir."
            )

            assert premier["status"] == "CONFIRMED", (
                "Statut de confirmation incorrect."
            )

            assert doublon["success"] is False, (
                "Une double réservation a été autorisée."
            )

            assert doublon["status"] == "ALREADY_BOOKED", (
                "Le créneau déjà réservé n'a pas été bloqué."
            )

            assert conflit["success"] is False, (
                "Un conflit de ressources a été autorisé."
            )

            assert conflit["status"] == "RESOURCE_CONFLICT", (
                "Le conflit de ressources n'a pas été identifié."
            )

            assert rdvs_apres == rdvs_avant + 1, (
                "Nombre de rendez-vous incohérent."
            )

            assert statut_a == "BOOKED", (
                "Le premier créneau n'a pas été marqué BOOKED."
            )

            assert statut_b == "AVAILABLE", (
                "Le second créneau ne doit pas changer de statut."
            )

            assert ressources_enregistrees == 1, (
                "Les ressources ne sont pas enregistrées."
            )

            print("\n" + "=" * 65)
            print("TOUS LES TESTS SONT RÉUSSIS")
            print("=" * 65)

        finally:
            # Restaurer la connexion originale.
            booking.get_connection = connexion_originale

    print("\nCopie temporaire supprimée.")
    print("Base principale SQLite inchangée.")


if __name__ == "__main__":
    main()
