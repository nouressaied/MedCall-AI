
"""Gestion des ressources du calendrier MedCall-AI.

Les disponibilités proviennent exclusivement de SQLite.

Contrôles :
- Date et horaire
- Horaires du centre
- Durée de l'examen
- Équipement
- Salle
- Médecin si requis
- Absences médicales
- Collisions avec les rendez-vous existants

Un examen non configuré reste non réservable.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.storage.database import HORIZON_RESERVATION_JOURS

TZ = ZoneInfo("Africa/Tunis")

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


def moment_slot(date, heure):
    try:
        return datetime.strptime(
            f"{date} {heure}",
            "%Y-%m-%d %H:%M"
        ).replace(tzinfo=TZ)

    except (TypeError, ValueError):
        return None


def verifier_horaires_centre(debut, fin):
    """Vérifie les horaires du centre de simulation."""

    if fin.date() != debut.date():
        return {
            "status": "UNSUPPORTED_OVERNIGHT",
            "available": False
        }

    jour = debut.weekday()
    heure = debut.strftime("%H:%M")

    # Dimanche : fermé.
    if jour == 6:
        return {
            "status": "CENTER_CLOSED",
            "available": False
        }

    # Samedi : matin uniquement.
    if jour == 5:
        if (
            heure not in HORAIRES_SAMEDI
            or fin.time() > datetime.strptime(
                "13:00", "%H:%M"
            ).time()
        ):
            return {
                "status": "OUTSIDE_OPENING_HOURS",
                "available": False
            }

        return {
            "status": "OK",
            "available": True
        }

    # Lundi à vendredi.
    if heure not in HORAIRES_SEMAINE:
        return {
            "status": "OUTSIDE_OPENING_HOURS",
            "available": False
        }

    return {
        "status": "OK",
        "available": True
    }


def verifier_ressources(conn, slot, *, exclude_appointment_id=None):
    """
    Vérifie qu'un créneau peut être proposé.

    Cette fonction ne modifie pas SQLite.

    Au moment de confirmer une réservation,
    elle doit être appelée sous BEGIN IMMEDIATE.
    """

    debut = moment_slot(
        slot["slot_date"],
        slot["slot_time"]
    )

    if debut is None:
        return {
            "status": "INVALID_DATETIME",
            "available": False
        }

    maintenant = datetime.now(TZ)

    if debut <= maintenant:
        return {
            "status": "PAST_DATETIME",
            "available": False
        }

    if debut.date() > (
        maintenant.date()
        + timedelta(days=HORIZON_RESERVATION_JOURS)
    ):
        return {
            "status": "OUT_OF_HORIZON",
            "available": False
        }

    # Configuration de l'examen.
    regle = conn.execute(
        """
        SELECT
            duration_minutes,
            required_equipment_modality,
            required_room_type,
            requires_doctor
        FROM exam_requirements
        WHERE exam_id = ?
        """,
        (slot["exam_id"],)
    ).fetchone()

    if (
        regle is None
        or not regle["required_equipment_modality"]
        or not regle["required_room_type"]
    ):
        return {
            "status": "RESOURCE_CONFIGURATION_REQUIRED",
            "available": False
        }

    duree = regle["duration_minutes"]

    if (
        not isinstance(duree, int)
        or duree <= 0
    ):
        return {
            "status": "INVALID_DURATION",
            "available": False
        }

    fin = debut + timedelta(minutes=duree)

    # Vérifier les horaires du centre.
    horaires = verifier_horaires_centre(
        debut,
        fin
    )

    if not horaires["available"]:
        return horaires

    # Équipements disponibles.
    appareils = conn.execute(
        """
        SELECT equipment_id
        FROM equipment
        WHERE modality = ?
          AND active = 1
        ORDER BY equipment_id
        """,
        (
            regle["required_equipment_modality"],
        )
    ).fetchall()

    # Salles disponibles.
    salles = conn.execute(
        """
        SELECT room_id
        FROM rooms
        WHERE room_type = ?
          AND active = 1
        ORDER BY room_id
        """,
        (
            regle["required_room_type"],
        )
    ).fetchall()

    if not appareils or not salles:
        return {
            "status": "NO_CONFIGURED_RESOURCE",
            "available": False
        }

    # Médecins si nécessaires.
    medecins = [None]

    if regle["requires_doctor"]:

        medecins = conn.execute(
            """
            SELECT DISTINCT d.doctor_id
            FROM doctors d
            JOIN doctor_schedules ds
              ON ds.doctor_id = d.doctor_id
            WHERE d.active = 1
              AND ds.weekday = ?
              AND ds.start_time <= ?
              AND ds.end_time >= ?
            ORDER BY d.doctor_id
            """,
            (
                debut.isoweekday(),
                debut.strftime("%H:%M"),
                fin.strftime("%H:%M")
            )
        ).fetchall()

        medecins = [
            row["doctor_id"]
            for row in medecins
        ]

        medecins = [
            doctor_id
            for doctor_id in medecins
            if not conn.execute(
                """
                SELECT 1
                FROM doctor_unavailability
                WHERE doctor_id = ?
                  AND start_at < ?
                  AND end_at > ?
                LIMIT 1
                """,
                (
                    doctor_id,
                    fin.strftime("%Y-%m-%d %H:%M"),
                    debut.strftime("%Y-%m-%d %H:%M")
                )
            ).fetchone()
        ]

        if not medecins:
            return {
                "status": "NO_AVAILABLE_DOCTOR",
                "available": False
            }

    # Rendez-vous existants pour le jour concerné.
    rdvs = conn.execute(
        """
        SELECT
            s.slot_date,
            s.slot_time,
            s.exam_id,
            COALESCE(
                er.duration_minutes, 30
            ) AS duration_minutes,
            ar.appointment_id
                AS resource_appointment_id,
            ar.doctor_id,
            ar.equipment_id,
            ar.room_id
        FROM appointments a
        JOIN slots s
          ON s.slot_id = a.slot_id
        LEFT JOIN exam_requirements er
          ON er.exam_id = s.exam_id
        LEFT JOIN appointment_resources ar
          ON ar.appointment_id = a.appointment_id
        WHERE s.slot_date = ? AND (? IS NULL OR a.appointment_id <> ?)
        """,
        (debut.date().isoformat(), exclude_appointment_id, exclude_appointment_id)
    ).fetchall()

    collisions = []

    for rdv in rdvs:

        rdv_debut = moment_slot(
            rdv["slot_date"],
            rdv["slot_time"]
        )

        if rdv_debut is None:
            return {
                "status": "LEGACY_DATA_REVIEW_REQUIRED",
                "available": False
            }

        rdv_fin = rdv_debut + timedelta(
            minutes=rdv["duration_minutes"]
        )

        # Chevauchement réel des intervalles.
        if debut < rdv_fin and rdv_debut < fin:

            # Ancienne réservation sans ressources :
            # blocage prudent.
            if rdv["resource_appointment_id"] is None:
                return {
                    "status": "LEGACY_APPOINTMENT_CONFLICT",
                    "available": False
                }

            collisions.append(rdv)

    # Recherche d'une combinaison disponible.
    for appareil in appareils:
        for salle in salles:
            for medecin in medecins:

                equipment_id = appareil["equipment_id"]
                room_id = salle["room_id"]

                conflit = any(
                    rdv["equipment_id"] == equipment_id
                    or rdv["room_id"] == room_id
                    or (
                        medecin is not None
                        and rdv["doctor_id"] == medecin
                    )
                    for rdv in collisions
                )

                if conflit:
                    continue

                return {
                    "status": "AVAILABLE",
                    "available": True,
                    "resources": {
                        "equipment_id": equipment_id,
                        "room_id": room_id,
                        "doctor_id": medecin
                    }
                }

    return {
        "status": "RESOURCE_CONFLICT",
        "available": False
    }


def examen_configure(conn, exam_id):
    regle = conn.execute(
        """
        SELECT
            required_equipment_modality,
            required_room_type
        FROM exam_requirements
        WHERE exam_id = ?
        """,
        (exam_id,)
    ).fetchone()

    return bool(
        regle
        and regle["required_equipment_modality"]
        and regle["required_room_type"]
    )
