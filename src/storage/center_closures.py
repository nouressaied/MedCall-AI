
"""Calendrier des fermetures du centre MedCall."""

from src.storage.database import get_connection


def motif_fermeture(date, conn=None):

    own_connection = conn is None

    if own_connection:
        conn = get_connection()

    try:
        row = conn.execute(
            "SELECT reason FROM center_closures WHERE closure_date = ?",
            (str(date),)
        ).fetchone()

        return row[0] if row else None

    finally:
        if own_connection:
            conn.close()


def centre_est_ferme(date, conn=None):
    return motif_fermeture(date, conn) is not None


# MEDCALL_CENTER_OPENING_V1

def consulter_ouverture_centre(date):
    from datetime import datetime

    try:
        jour = datetime.strptime(
            str(date), "%Y-%m-%d"
        ).date()

    except (ValueError, TypeError):
        return {
            "status": "INVALID_DATE",
            "open": False
        }

    fermeture = motif_fermeture(
        jour.isoformat()
    )

    if fermeture:
        return {
            "status": "CENTER_CLOSED",
            "open": False,
            "date": jour.isoformat(),
            "reason": fermeture
        }

    if jour.weekday() == 6:
        return {
            "status": "CENTER_CLOSED",
            "open": False,
            "date": jour.isoformat(),
            "reason": "Fermeture hebdomadaire du dimanche"
        }

    return {
        "status": "CENTER_OPEN",
        "open": True,
        "date": jour.isoformat(),
        "opening_time": "08:00",
        "closing_time": (
            "13:00" if jour.weekday() == 5
            else "18:00"
        )
    }
