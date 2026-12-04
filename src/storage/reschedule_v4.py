"""Prototype fictif: recherche par correspondance, PAS authentification."""
from contextlib import closing
import sqlite3
from src.storage.database import get_connection
from src.storage.appointment_management import normaliser_nom
from src.storage.center_closures import motif_fermeture
from src.storage.resources import verifier_ressources

QUERY = '''SELECT a.appointment_id,a.patient_name,a.slot_id,s.exam_id,s.slot_date,s.slot_time
FROM appointments a JOIN slots s ON s.slot_id=a.slot_id WHERE s.status='BOOKED' '''

def rechercher(patient_name, reference=None, date=None):
    name = normaliser_nom(patient_name)
    if len(name.split()) < 2 or (reference is None and not date):
        return []
    clause, params = (' AND a.appointment_id=?', (reference,)) if reference is not None else (' AND s.slot_date=?', (date,))
    with closing(get_connection()) as conn:
        return [dict(r) for r in conn.execute(QUERY+clause+' ORDER BY s.slot_time,a.appointment_id', params)
                if normaliser_nom(r['patient_name']) == name]

def deplacer(original, new_slot_id, confirmation_explicite=False, *, expected_slot=None):
    if confirmation_explicite is not True:
        return False
    with closing(get_connection()) as conn:
        try:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute(QUERY+' AND a.appointment_id=?', (original['appointment_id'],)).fetchone()
            if row is None or any(row[k]!=original[k] for k in ('slot_id','exam_id','slot_date','slot_time','patient_name')):
                conn.rollback(); return False
            slot = conn.execute("SELECT * FROM slots WHERE slot_id=? AND status='AVAILABLE' AND exam_id=?", (new_slot_id,row['exam_id'])).fetchone()
            if slot is None or motif_fermeture(slot['slot_date'],conn):
                conn.rollback(); return False
            if expected_slot is not None and any(slot[k] != expected_slot.get(k) for k in ("slot_date", "slot_time")):
                conn.rollback(); return False
            # Exclude only the appointment being moved from conflict checks.
            # Rollback restores every changed row on failure.
            decision = verifier_ressources(conn,slot,exclude_appointment_id=row['appointment_id'])
            if not decision['available']:
                conn.rollback(); return False
            if conn.execute("UPDATE slots SET status='BOOKED' WHERE slot_id=? AND status='AVAILABLE'",(new_slot_id,)).rowcount!=1:
                raise sqlite3.IntegrityError('target changed')
            if conn.execute('UPDATE appointments SET slot_id=? WHERE appointment_id=? AND slot_id=?',(new_slot_id,row['appointment_id'],row['slot_id'])).rowcount!=1:
                raise sqlite3.IntegrityError('appointment changed')
            if conn.execute("UPDATE slots SET status='AVAILABLE' WHERE slot_id=? AND status='BOOKED'",(row['slot_id'],)).rowcount!=1:
                raise sqlite3.IntegrityError('old slot changed')
            conn.execute('DELETE FROM appointment_resources WHERE appointment_id=?',(row['appointment_id'],))
            r=decision['resources']
            conn.execute('INSERT INTO appointment_resources(appointment_id,doctor_id,equipment_id,room_id) VALUES(?,?,?,?)',(row['appointment_id'],r['doctor_id'],r['equipment_id'],r['room_id']))
            conn.commit(); return True
        except (sqlite3.Error, ValueError, KeyError, TypeError):
            conn.rollback(); return False
