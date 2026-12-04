"""Staff-only attendance status; never modifies slots or appointments."""
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from contextlib import closing

ZONE = ZoneInfo('Africa/Tunis')
PAST = 'Passé — à vérifier'
CHOICES = (PAST, 'Terminé', 'Absent')
DDL = '''CREATE TABLE IF NOT EXISTS appointment_status_history (
 event_id INTEGER PRIMARY KEY AUTOINCREMENT,
 appointment_id INTEGER NOT NULL, slot_id INTEGER NOT NULL,
 slot_date TEXT NOT NULL, slot_time TEXT NOT NULL,
 previous_status TEXT NOT NULL, new_status TEXT NOT NULL,
 changed_at TEXT NOT NULL, actor TEXT NOT NULL
)'''

class StatusError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def enrich(conn, row, now=None):
    now = now or datetime.now(ZONE)
    row['status'] = 'Confirmé'
    row['status_editable'] = False
    row['status_version'] = 0
    row['status_history'] = []
    row['end_at'] = None
    try:
        start = datetime.fromisoformat(row['date']+'T'+row['time']).replace(tzinfo=ZONE)
        duration = row['duration_minutes']
        if not isinstance(duration, int) or not 1 <= duration <= 480:
            return row
        end = start + timedelta(minutes=duration)
    except (ValueError, TypeError, KeyError):
        return row
    row['end_at'] = end.isoformat()
    if now < end:
        return row
    row['status'] = PAST
    row['status_editable'] = True
    history = conn.execute('''SELECT event_id, previous_status, new_status, changed_at, actor
        FROM appointment_status_history WHERE appointment_id=? AND slot_id=?
        AND slot_date=? AND slot_time=? ORDER BY event_id''',
        (row['id'],row['slot_id'],row['date'],row['time'])).fetchall()
    row['status_history'] = [dict(zip(('event_id','previous_status','new_status','changed_at','actor'),h)) for h in history]
    if history:
        row['status_version'] = history[-1][0]
        row['status'] = history[-1][2]
    return row


def update(db, appointment_id, slot_id, version, new_status, now=None):
    if new_status not in CHOICES:
        raise StatusError(422,'Statut non autorisé.')
    now = now or datetime.now(ZONE)
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=rw',uri=True,timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            raw = conn.execute('''SELECT a.appointment_id AS id,a.slot_id,s.slot_date AS date,s.slot_time AS time,
                er.duration_minutes FROM appointments a JOIN slots s ON s.slot_id=a.slot_id
                LEFT JOIN exam_requirements er ON er.exam_id=s.exam_id WHERE a.appointment_id=?''',(appointment_id,)).fetchone()
            if raw is None:
                raise StatusError(404,'Rendez-vous introuvable ou annulé.')
            row = enrich(conn,dict(raw),now)
            if row['slot_id'] != slot_id or row['status_version'] != version:
                raise StatusError(409,'La fiche a changé. Actualisez avant de réessayer.')
            if not row['status_editable']:
                raise StatusError(409,'Créneau non terminé ou durée non renseignée.')
            if row['status'] != new_status:
                conn.execute('''INSERT INTO appointment_status_history
                    (appointment_id,slot_id,slot_date,slot_time,previous_status,new_status,changed_at,actor)
                    VALUES(?,?,?,?,?,?,?,?)''',(appointment_id,slot_id,row['date'],row['time'],row['status'],new_status,now.isoformat(),'secretariat'))
            return enrich(conn,row,now)
