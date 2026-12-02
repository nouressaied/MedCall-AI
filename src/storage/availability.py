
"""Disponibilités futures avec vérification des équipements, salles et médecins."""
from datetime import datetime
from zoneinfo import ZoneInfo

from src.storage.database import get_connection
from src.storage.center_closures import motif_fermeture
from src.storage.calendar import assurer_calendrier_glissant
from src.storage.resources import verifier_ressources, moment_slot

TZ = ZoneInfo('Africa/Tunis')


def verifier_disponibilite(exam_id, date, heure):
    if not exam_id or not date or not heure:
        return {
            'status': 'MISSING_INFORMATION',
            'available': False,
            'message': 'Examen, date ou heure manquants.'
        }

    moment = moment_slot(date, heure)
    if moment is None:
        return {
            'status': 'INVALID_DATETIME',
            'available': False,
            'message': 'Date ou heure invalide.'
        }

    if moment <= datetime.now(TZ):
        return {
            'status': 'PAST_DATETIME',
            'available': False,
            'message': 'Cet horaire est déjà passé.'
        }

    # MEDCALL_CLOSURES_AVAILABILITY_V1
    fermeture = motif_fermeture(date)

    if fermeture:
        return {
            'status': 'CENTER_CLOSED',
            'available': False,
            'message': 'Le centre est ferme : ' + fermeture
        }

    assurer_calendrier_glissant(exam_id)

    with get_connection() as conn:
        slot = conn.execute(
            '''SELECT slot_id, exam_id, slot_date, slot_time, status
               FROM slots
               WHERE exam_id=? AND slot_date=? AND slot_time=?
               LIMIT 1''',
            (exam_id, date, heure)
        ).fetchone()

        if slot is None:
            return {
                'status': 'NOT_FOUND',
                'available': False,
                'message': "Cet horaire ne figure pas dans le calendrier."
            }

        slot = dict(slot)

        if slot['status'] == 'BOOKED':
            return {
                'status': 'BOOKED',
                'available': False,
                'slot': slot,
                'message': 'Ce créneau est déjà réservé pour cet examen.'
            }

        if slot['status'] != 'AVAILABLE':
            return {'status': 'UNKNOWN_STATUS', 'available': False}

        resultat = verifier_ressources(conn, slot)
        resultat['slot'] = slot

        if resultat['available']:
            resultat['message'] = (
                'Ce créneau et ses ressources sont disponibles.'
            )
        else:
            resultat['message'] = (
                'Ce créneau ne peut pas être proposé : '
                + resultat['status'].replace('_', ' ').lower() + '.'
            )

        return resultat


def _rechercher(exam_id, limite=5, date=None, date_min=None):
    if not exam_id:
        return []

    try:
        limite = max(1, min(int(limite), 10000))
    except (ValueError, TypeError):
        return []

    if date:
        try:
            jour = datetime.strptime(date, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return []

        if jour < datetime.now(TZ).date():
            return []

    assurer_calendrier_glissant(exam_id)
    maintenant = datetime.now(TZ)

    with get_connection() as conn:
        sql = '''
            SELECT slot_id, exam_id, slot_date, slot_time, status
            FROM slots
            WHERE exam_id=? AND status='AVAILABLE'
              AND NOT EXISTS (
                  SELECT 1 FROM center_closures c
                  WHERE c.closure_date = slots.slot_date
              )
              AND (
                slot_date > ?
                OR (slot_date = ? AND slot_time > ?)
              )
        '''
        params = [
            exam_id,
            maintenant.date().isoformat(),
            maintenant.date().isoformat(),
            maintenant.strftime('%H:%M')
        ]

        if date:
            sql += ' AND slot_date = ?'
            params.append(date)
        elif date_min:
            sql += ' AND slot_date >= ?'
            params.append(date_min)

        sql += ' ORDER BY slot_date, slot_time'

        resultat = []
        for row in conn.execute(sql, params):
            slot = dict(row)
            if verifier_ressources(conn, slot)['available']:
                resultat.append(slot)
                if len(resultat) >= limite:
                    break

        return resultat


def rechercher_creneaux(exam_id, limite=5, date_min=None):
    return _rechercher(
        exam_id,
        limite=limite,
        date_min=date_min
    )


def rechercher_creneaux_par_date(exam_id, date, limite=5):
    return _rechercher(
        exam_id,
        limite=limite,
        date=date
    )


if __name__ == '__main__':
    import json

    print(
        json.dumps(
            rechercher_creneaux('EX001', limite=5),
            ensure_ascii=False,
            indent=2
        )
    )
