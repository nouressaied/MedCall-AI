
"""Calendrier glissant de démonstration de MedCall-AI.

Le calendrier SQLite constitue la source de référence pour les
créneaux et les rendez-vous de la simulation.

Horaires des créneaux :
- Lundi à vendredi : 09:00, 11:00, 14:00, 16:00
- Samedi : 09:00, 11:00
- Dimanche : fermé

Les rendez-vous et créneaux existants ne sont jamais supprimés.
Le calendrier prolonge les examens disposant déjà d'un gabarit.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import sqlite3

from src.storage.database import get_connection
from src.storage.center_closures import centre_est_ferme


TIMEZONE = ZoneInfo("Africa/Tunis")
HORIZON_JOURS = 90

HORAIRES_SEMAINE = (
    "09:00",
    "11:00",
    "14:00",
    "16:00",
)

HORAIRES_SAMEDI = (
    "09:00",
    "11:00",
)


def horaires_autorises(jour):
    """Retourne les heures de début autorisées pour une date."""

    # weekday() : lundi=0, ..., samedi=5, dimanche=6
    if jour.weekday() == 6:
        return ()

    if jour.weekday() == 5:
        return HORAIRES_SAMEDI

    return HORAIRES_SEMAINE


def assurer_calendrier_glissant(
    exam_id,
    jours=HORIZON_JOURS
):
    """
    Prolonge les créneaux futurs d'un examen.

    - Conserve les créneaux déjà enregistrés.
    - Reprend les horaires historiques autorisés.
    - Ne crée rien si l'examen n'a pas de gabarit.
    - Respecte la fermeture du dimanche et du samedi après-midi.
    """

    if not exam_id:
        return {
            "status": "INVALID_EXAM",
            "created": 0
        }

    if not isinstance(jours, int) or not 1 <= jours <= 90:
        raise ValueError(
            "jours doit être compris entre 1 et 90"
        )

    aujourd_hui = datetime.now(TIMEZONE).date()
    fin = aujourd_hui + timedelta(days=jours)

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")

        derniere = connection.execute(
            """
            SELECT MAX(slot_date)
            FROM slots
            WHERE exam_id = ?
            """,
            (exam_id,)
        ).fetchone()[0]

        if not derniere:
            connection.rollback()

            return {
                "status": "NO_TEMPLATE",
                "created": 0
            }

        # Horaires déjà présents dans le calendrier.
        gabarits = connection.execute(
            """
            SELECT DISTINCT
                strftime('%w', slot_date) AS jour_semaine,
                slot_time
            FROM slots
            WHERE exam_id = ?
            ORDER BY jour_semaine, slot_time
            """,
            (exam_id,)
        ).fetchall()

        horaires = {}

        for ligne in gabarits:
            jour_semaine = ligne[0]
            heure = ligne[1]

            if jour_semaine is not None and heure:
                horaires.setdefault(
                    jour_semaine, set()
                ).add(heure)

        derniere_date = datetime.strptime(
            derniere,
            "%Y-%m-%d"
        ).date()

        debut = max(
            derniere_date + timedelta(days=1),
            aujourd_hui
        )

        ajoutes = 0
        jour = debut

        while jour <= fin:

            # Dimanche : aucune création.
            # MEDCALL_CLOSURES_AVAILABILITY_V1
            if (
                jour.weekday() == 6
                or centre_est_ferme(
                    jour.isoformat(), connection
                )
            ):
                jour += timedelta(days=1)
                continue

            # SQLite : dimanche=0, lundi=1 ... samedi=6
            numero = str((jour.weekday() + 1) % 7)

            heures_existantes = horaires.get(
                numero,
                set()
            )

            heures_possibles = horaires_autorises(jour)

            # Conserver seulement les horaires historiques
            # compatibles avec l'ouverture du centre.
            heures_du_jour = sorted(
                heure
                for heure in heures_existantes
                if heure in heures_possibles
            )

            for heure in heures_du_jour:

                resultat = connection.execute(
                    """
                    INSERT INTO slots (
                        exam_id,
                        slot_date,
                        slot_time,
                        status
                    )
                    SELECT ?, ?, ?, 'AVAILABLE'
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM slots
                        WHERE exam_id = ?
                          AND slot_date = ?
                          AND slot_time = ?
                    )
                    """,
                    (
                        exam_id,
                        jour.isoformat(),
                        heure,
                        exam_id,
                        jour.isoformat(),
                        heure
                    )
                )

                ajoutes += resultat.rowcount

            jour += timedelta(days=1)

        connection.commit()

        return {
            "status": "OK",
            "created": ajoutes,
            "last_date": fin.isoformat()
        }

    except (sqlite3.Error, ValueError):
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":

    print("=== CALENDRIER MEDCALL-AI ===")

    print(
        assurer_calendrier_glissant("EX001")
    )
