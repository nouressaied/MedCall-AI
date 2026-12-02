
"""Configure explicitement les ressources par exam_id du catalogue.

Exemple :
python configure_exam_resources.py EX001 IRM 30

Avec médecin obligatoire :
python configure_exam_resources.py EX001 IRM 30 --doctor

Les modalités doivent correspondre exactement aux valeurs de :
- equipment.modality
- rooms.room_type
"""
import argparse

from src.storage.database import (
    get_connection,
    initialiser_database
)


def main():
    parser = argparse.ArgumentParser(
        description='Configuration DEMO des ressources par examen'
    )

    parser.add_argument(
        'exam_id',
        help='Identifiant exact du catalogue, ex. EX001'
    )

    parser.add_argument(
        'modality',
        help='IRM, SCANNER ou RADIOGRAPHIE dans les données DEMO'
    )

    parser.add_argument(
        'minutes',
        type=int,
        help="Durée d'occupation de la salle et de l'appareil"
    )

    parser.add_argument(
        '--doctor',
        action='store_true',
        help='Médecin requis pendant tout le créneau'
    )

    args = parser.parse_args()

    if not 1 <= args.minutes <= 480:
        parser.error(
            'La durée doit être entre 1 et 480 minutes'
        )

    initialiser_database()

    with get_connection() as conn:

        existe = conn.execute(
            '''SELECT 1
               FROM slots
               WHERE exam_id=?
               LIMIT 1''',
            (args.exam_id,)
        ).fetchone()

        if not existe:
            parser.error(
                "Aucun créneau existant pour cet exam_id. "
                "Vérifiez le catalogue."
            )

        equip = conn.execute(
            '''SELECT COUNT(*)
               FROM equipment
               WHERE modality=? AND active=1''',
            (args.modality,)
        ).fetchone()[0]

        salles = conn.execute(
            '''SELECT COUNT(*)
               FROM rooms
               WHERE room_type=? AND active=1''',
            (args.modality,)
        ).fetchone()[0]

        if not equip or not salles:
            parser.error(
                'Aucun appareil ou salle active '
                'de cette modalité.'
            )

        conn.execute(
            '''INSERT INTO exam_requirements
               (
                   exam_id,
                   duration_minutes,
                   modality,
                   required_equipment_modality,
                   required_room_type,
                   requires_doctor
               )
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(exam_id) DO UPDATE SET
                   duration_minutes=excluded.duration_minutes,
                   modality=excluded.modality,
                   required_equipment_modality=excluded.required_equipment_modality,
                   required_room_type=excluded.required_room_type,
                   requires_doctor=excluded.requires_doctor''',
            (
                args.exam_id,
                args.minutes,
                args.modality,
                args.modality,
                args.modality,
                int(args.doctor)
            )
        )

        conn.commit()

    print(
        f'Configuration DEMO enregistrée : '
        f'{args.exam_id}, {args.modality}, '
        f'{args.minutes} min, '
        f'médecin requis={args.doctor}'
    )


if __name__ == '__main__':
    main()
