"""MedCall-AI : annulation de démonstration sans code patient.
Le nom, la date et l’heure ne prouvent pas l’identité du demandeur.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import datetime

from src.storage.database import get_connection

def normaliser_nom(value):
    txt = unicodedata.normalize('NFKD', str(value or '').strip().casefold())
    txt = ''.join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r'\b(?:nom de|je m appelle|mon nom est|mme|madame|monsieur)\b', ' ', txt)
    return ' '.join(re.findall(r'[a-z]+', txt))



# MEDCALL_CANCELLATION_V2
def rechercher_rendez_vous(patient_name, date, time=None):
    """Recherche de demonstration, sans verification d'identite."""

    if not normaliser_nom(patient_name) or not date:
        return []

    query = """
        SELECT a.appointment_id, a.patient_name, s.exam_id,
               s.slot_date, s.slot_time,
               EXISTS(
                   SELECT 1 FROM appointment_verifications v
                   WHERE v.appointment_id = a.appointment_id
               ) AS has_code
        FROM appointments a
        JOIN slots s ON a.slot_id = s.slot_id
        WHERE s.slot_date = ?
          AND s.status = 'BOOKED'
    """

    params = [date]

    if time is not None:
        query += " AND s.slot_time = ?"
        params.append(time)

    query += " ORDER BY s.slot_time, a.appointment_id"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return [
        dict(row) for row in rows
        if normaliser_nom(row["patient_name"])
        == normaliser_nom(patient_name)
    ]


def annuler_rendez_vous(appointment_id, patient_name, date, time,
                        confirmation_explicite=False,
                        motif="Annulation demandée par le patient"):
    """Annule directement dans SQLite uniquement après correspondance complète.

    ATTENTION : nom/date/heure ne constituent PAS une authentification.
    Réservé au centre fictif universitaire, pas à un service médical réel.
    Toutes les écritures (archive, suppression, libération) sont atomiques.
    """
    if not confirmation_explicite:
        return {"success": False, "status": "CONFIRMATION_REQUIRED",
                "message": "Confirmation explicite requise."}
    if not normaliser_nom(patient_name):
        return {"success": False, "status": "INVALID_PATIENT_NAME",
                "message": "Nom du patient invalide."}
    try:
        datetime.strptime(str(date), "%Y-%m-%d")
        datetime.strptime(str(time), "%H:%M")
        appointment_id = int(appointment_id)
        if appointment_id <= 0:
            raise ValueError
    except (ValueError, TypeError):
        return {"success": False, "status": "INVALID_INPUT",
                "message": "Date, heure ou référence invalide."}

    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Revérifier les critères au moment exact de l'annulation.
        candidates = conn.execute("""
            SELECT a.appointment_id, a.patient_name, a.slot_id, a.created_at,
                   s.exam_id, s.slot_date, s.slot_time, s.status AS slot_status,
                   ar.doctor_id, ar.equipment_id, ar.room_id
            FROM appointments a
            JOIN slots s ON s.slot_id = a.slot_id
            LEFT JOIN appointment_resources ar
                ON ar.appointment_id = a.appointment_id
            WHERE s.slot_date = ? AND s.slot_time = ? AND s.status = 'BOOKED'
        """, (date, time)).fetchall()
        matches = [row for row in candidates
                   if normaliser_nom(row["patient_name"]) == normaliser_nom(patient_name)]
        if len(matches) != 1 or matches[0]["appointment_id"] != appointment_id:
            conn.rollback()
            return {"success": False, "status": "NOT_UNIQUE_OR_NOT_FOUND",
                    "message": "Rendez-vous introuvable ou ambigu : aucune annulation effectuée."}
        row = matches[0]
        conn.execute("""
            INSERT INTO appointment_cancellations (
                original_appointment_id, original_slot_id, patient_name,
                exam_id, slot_date, slot_time, original_created_at,
                reason, verification_method, doctor_id, equipment_id, room_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (row["appointment_id"], row["slot_id"], row["patient_name"],
              row["exam_id"], row["slot_date"], row["slot_time"],
              row["created_at"], motif, "NAME_DATE_TIME_UNVERIFIED",
              row["doctor_id"], row["equipment_id"], row["room_id"]))
        # Les ressources liées et éventuels anciens codes sont supprimés
        # par les contraintes ON DELETE CASCADE.
        deleted = conn.execute(
            "DELETE FROM appointments WHERE appointment_id = ?",
            (appointment_id,)
        )
        if deleted.rowcount != 1:
            raise sqlite3.IntegrityError("Suppression du rendez-vous impossible")
        freed = conn.execute(
            "UPDATE slots SET status='AVAILABLE' "
            "WHERE slot_id=? AND status='BOOKED'", (row["slot_id"],)
        )
        if freed.rowcount != 1:
            raise sqlite3.IntegrityError("Libération du créneau impossible")
        conn.commit()
        return {"success": True, "status": "CANCELLED",
                "appointment_id": appointment_id, "slot_id": row["slot_id"],
                "date": row["slot_date"], "time": row["slot_time"],
                "message": "Rendez-vous annulé ; le créneau est de nouveau disponible."}
    except sqlite3.Error:
        conn.rollback()
        return {"success": False, "status": "DATABASE_ERROR",
                "message": "Annulation non effectuée ; la base n'a pas été modifiée."}
    finally:
        conn.close()
