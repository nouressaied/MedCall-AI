"""Réservation atomique avec attribution des ressources, sans code patient."""
import sqlite3
from src.storage.center_closures import motif_fermeture
from src.storage.database import get_connection
from src.storage.resources import verifier_ressources


def reserver_creneau(slot_id, patient_name):
    nom = patient_name.strip() if isinstance(patient_name, str) else ''
    if not nom:
        return {'status': 'MISSING_PATIENT_NAME', 'success': False, 'message': 'Le nom du patient est obligatoire.'}
    try:
        slot_id = int(slot_id)
        if slot_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return {'status': 'INVALID_SLOT', 'success': False, 'message': 'Identifiant de créneau invalide.'}

    conn = get_connection()
    try:
        conn.execute('BEGIN IMMEDIATE')
        slot = conn.execute('''SELECT slot_id, exam_id, slot_date, slot_time, status
                               FROM slots WHERE slot_id = ?''', (slot_id,)).fetchone()
        if slot is None:
            conn.rollback()
            return {'status': 'NOT_FOUND', 'success': False, 'message': "Le créneau n'existe pas."}
        if slot['status'] != 'AVAILABLE':
            conn.rollback()
            return {'status': 'ALREADY_BOOKED', 'success': False, 'message': "Le créneau n'est plus disponible."}

        # MEDCALL_CLOSURES_V1
        fermeture = motif_fermeture(slot["slot_date"], conn)

        if fermeture:
            conn.rollback()
            return {
                "status": "CENTER_CLOSED",
                "success": False,
                "message": (
                    "Le centre est ferme le "
                    + slot["slot_date"]
                    + " : "
                    + fermeture
                    + ". Veuillez choisir une autre date."
                )
            }

        decision = verifier_ressources(conn, slot)
        if not decision['available']:
            conn.rollback()
            return {'status': decision['status'], 'success': False, 'message': 'Les ressources médicales nécessaires ne sont pas disponibles.'}
        updated = conn.execute("UPDATE slots SET status='BOOKED' WHERE slot_id=? AND status='AVAILABLE'", (slot_id,))
        if updated.rowcount != 1:
            conn.rollback()
            return {'status': 'ALREADY_BOOKED', 'success': False, 'message': "Le créneau n'est plus disponible."}
        appointment_id = conn.execute('INSERT INTO appointments (slot_id, patient_name) VALUES (?, ?)', (slot_id, nom)).lastrowid
        resources = decision['resources']
        conn.execute('''INSERT INTO appointment_resources
                        (appointment_id, doctor_id, equipment_id, room_id)
                        VALUES (?, ?, ?, ?)''',
                     (appointment_id, resources['doctor_id'], resources['equipment_id'], resources['room_id']))
        conn.commit()
        return {
            'status': 'CONFIRMED', 'success': True, 'appointment_id': appointment_id,
            'slot_id': slot_id, 'exam_id': slot['exam_id'], 'date': slot['slot_date'],
            'time': slot['slot_time'], 'patient_name': nom, 'resources': resources,
            'message': 'Réservation confirmée dans le calendrier.'
        }
    except sqlite3.Error:
        conn.rollback()
        return {'status': 'DATABASE_ERROR', 'success': False,
                'message': "Erreur d'enregistrement de la réservation."}
    finally:
        conn.close()
