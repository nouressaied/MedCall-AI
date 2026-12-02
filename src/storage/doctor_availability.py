
"""Consultation des disponibilités des médecins - MedCall-AI.

Les informations proviennent exclusivement de SQLite.
Ce module ne modifie pas la base de données.
"""

import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.storage.database import get_connection
from src.storage.center_closures import motif_fermeture

TZ = ZoneInfo("Africa/Tunis")


def normaliser(texte):
    texte = unicodedata.normalize(
        "NFD", str(texte or "").lower()
    )
    texte = "".join(
        c for c in texte
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(texte.split())


def rechercher_medecin(nom):
    """Identifie un médecin actif par son nom."""

    recherche = normaliser(nom)

    if len(recherche) < 3:
        return {
            "status": "INVALID_NAME",
            "doctor": None
        }

    with get_connection() as conn:
        medecins = conn.execute(
            """
            SELECT doctor_id, full_name, specialty
            FROM doctors
            WHERE active = 1
            ORDER BY full_name
            """
        ).fetchall()

    correspondances = [
        dict(medecin)
        for medecin in medecins
        if recherche in normaliser(medecin["full_name"])
    ]

    if not correspondances:
        return {
            "status": "DOCTOR_NOT_FOUND",
            "doctor": None
        }

    if len(correspondances) > 1:
        return {
            "status": "AMBIGUOUS_DOCTOR",
            "doctor": None
        }

    return {
        "status": "FOUND",
        "doctor": correspondances[0]
    }


def verifier_disponibilite_medecin(nom, date, heure):
    """Vérifie la disponibilité d'un médecin à une date et heure.

    Il s'agit d'une consultation, pas d'une réservation.
    """

    identification = rechercher_medecin(nom)

    if identification["status"] != "FOUND":
        return {
            "available": False,
            "status": identification["status"]
        }

    medecin = identification["doctor"]

    try:
        moment = datetime.strptime(
            f"{date} {heure}",
            "%Y-%m-%d %H:%M"
        ).replace(tzinfo=TZ)
    except (TypeError, ValueError):
        return {
            "available": False,
            "status": "INVALID_DATETIME"
        }

    if moment <= datetime.now(TZ):
        return {
            "available": False,
            "status": "PAST_DATETIME"
        }

    doctor_id = medecin["doctor_id"]

    with get_connection() as conn:

        # MEDCALL_DOCTOR_CLOSURES_V1
        fermeture = motif_fermeture(
            moment.date().isoformat(), conn
        )

        if fermeture:
            return {
                "available": False,
                "status": "CENTER_CLOSED",
                "doctor": medecin,
                "date": date,
                "time": heure,
                "reason": fermeture
            }


        # 1. Vérification des horaires habituels
        horaires = conn.execute(
            """
            SELECT start_time, end_time
            FROM doctor_schedules
            WHERE doctor_id = ?
              AND weekday = ?
            """,
            (doctor_id, moment.isoweekday())
        ).fetchall()

        travaille = any(
            debut["start_time"] <= heure < debut["end_time"]
            for debut in horaires
        )

        if not travaille:
            return {
                "available": False,
                "status": "OUTSIDE_WORKING_HOURS",
                "doctor": medecin
            }

        # 2. Vérification des absences
        moment_texte = moment.strftime("%Y-%m-%d %H:%M")

        absence = conn.execute(
            """
            SELECT 1
            FROM doctor_unavailability
            WHERE doctor_id = ?
              AND start_at <= ?
              AND end_at > ?
            LIMIT 1
            """,
            (doctor_id, moment_texte, moment_texte)
        ).fetchone()

        if absence:
            return {
                "available": False,
                "status": "DOCTOR_UNAVAILABLE",
                "doctor": medecin
            }

        # 3. Vérification des rendez-vous existants
        rendez_vous = conn.execute(
            """
            SELECT
                s.slot_date,
                s.slot_time,
                COALESCE(
                    er.duration_minutes, 30
                ) AS duration_minutes
            FROM appointments a
            JOIN slots s
                ON s.slot_id = a.slot_id
            JOIN appointment_resources ar
                ON ar.appointment_id = a.appointment_id
            LEFT JOIN exam_requirements er
                ON er.exam_id = s.exam_id
            WHERE ar.doctor_id = ?
              AND s.slot_date = ?
              AND s.status = 'BOOKED'
            """,
            (doctor_id, date)
        ).fetchall()

        for rdv in rendez_vous:
            debut = datetime.strptime(
                f"{rdv['slot_date']} {rdv['slot_time']}",
                "%Y-%m-%d %H:%M"
            ).replace(tzinfo=TZ)

            fin = debut + timedelta(
                minutes=rdv["duration_minutes"]
            )

            if debut <= moment < fin:
                return {
                    "available": False,
                    "status": "DOCTOR_BUSY",
                    "doctor": medecin
                }

    return {
        "available": True,
        "status": "AVAILABLE",
        "doctor": medecin,
        "date": date,
        "time": heure
    }




# MEDCALL_COLLECTIVE_DOCTOR_AVAILABILITY_V1

def rechercher_medecins_disponibles(date, heure=None):
    """Consultation collective sans reservation."""

    try:
        jour = datetime.strptime(date, "%Y-%m-%d").date()

        if heure is not None:
            datetime.strptime(heure, "%H:%M")

    except (TypeError, ValueError):
        return {
            "status": "INVALID_DATETIME",
            "doctors": []
        }

    maintenant = datetime.now(TZ)

    if jour < maintenant.date():
        return {
            "status": "PAST_DATETIME",
            "doctors": []
        }

    if heure is not None:
        moment = datetime.strptime(
            f"{date} {heure}", "%Y-%m-%d %H:%M"
        ).replace(tzinfo=TZ)

        if moment <= maintenant:
            return {
                "status": "PAST_DATETIME",
                "doctors": []
            }

    with get_connection() as conn:

        fermeture = motif_fermeture(
            jour.isoformat(), conn
        )

        if fermeture:
            return {
                "status": "CENTER_CLOSED",
                "date": date,
                "time": heure,
                "reason": fermeture,
                "doctors": []
            }

        medecins = conn.execute("""
            SELECT doctor_id, full_name, specialty
            FROM doctors
            WHERE active = 1
            ORDER BY doctor_id
        """).fetchall()

        horaires = conn.execute("""
            SELECT doctor_id, start_time, end_time
            FROM doctor_schedules
            WHERE weekday = ?
            ORDER BY doctor_id, start_time
        """, (jour.isoweekday(),)).fetchall()

    disponibles = []

    for medecin in medecins:

        if heure is not None:
            verification = verifier_disponibilite_medecin(
                medecin["full_name"], date, heure
            )

            if verification.get("available"):
                disponibles.append({
                    "doctor_id": medecin["doctor_id"],
                    "full_name": medecin["full_name"],
                    "specialty": medecin["specialty"],
                    "available_at": heure
                })

            continue

        # Recherche d'un moment libre dans la journee.
        # Verification minute par minute avec le service existant.

        plages = [
            h for h in horaires
            if h["doctor_id"] == medecin["doctor_id"]
        ]

        premier_moment = None

        for plage in plages:

            debut = datetime.strptime(
                f"{date} {plage['start_time']}",
                "%Y-%m-%d %H:%M"
            ).replace(tzinfo=TZ)

            fin = datetime.strptime(
                f"{date} {plage['end_time']}",
                "%Y-%m-%d %H:%M"
            ).replace(tzinfo=TZ)

            moment = debut

            if moment <= maintenant:
                moment = maintenant.replace(
                    second=0, microsecond=0
                ) + timedelta(minutes=1)

            while moment < fin:

                heure_test = moment.strftime("%H:%M")

                verification = verifier_disponibilite_medecin(
                    medecin["full_name"], date, heure_test
                )

                if verification.get("available"):
                    premier_moment = heure_test
                    break

                moment += timedelta(minutes=1)

            if premier_moment is not None:
                break

        if premier_moment is not None:
            disponibles.append({
                "doctor_id": medecin["doctor_id"],
                "full_name": medecin["full_name"],
                "specialty": medecin["specialty"],
                "available_at": premier_moment
            })

    return {
        "status": "SUCCESS" if disponibles else "NO_DOCTORS_AVAILABLE",
        "date": date,
        "time": heure,
        "doctors": disponibles
    }


if __name__ == "__main__":

    tests = [
        ("Amira", "2026-11-20", "10:00"),
        ("Amira", "2026-11-21", "10:00"),
        ("Karim", "2026-11-20", "15:00"),
        ("Karim", "2026-11-20", "09:00")
    ]

    for nom, date, heure in tests:
        resultat = verifier_disponibilite_medecin(
            nom, date, heure
        )

        print(
            f"{nom} | {date} | {heure} :",
            resultat["status"]
        )
