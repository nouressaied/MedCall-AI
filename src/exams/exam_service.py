
from src.exams.matcher import rechercher_examen_par_entites
from src.storage.database import get_connection
from src.storage.resources import examen_configure
from src.storage.availability import (
    verifier_disponibilite,
    rechercher_creneaux,
    rechercher_creneaux_par_date,
)


def consulter_examen(
    entites,
    question=None,
    date=None,
    heure=None,
    limite=3
):
    """
    Relie :
      - Matcher catalogue
      - Configuration SQLite
      - Disponibilités SQLite

    Ne crée et ne confirme aucune réservation.
    """

    identification = rechercher_examen_par_entites(
        entites,
        question=question
    )

    if identification["status"] != "PENDING_CONFIRMATION":
        return identification

    examen = identification["exam"]
    exam_id = examen["exam_id"]
    nom = examen["nom_examen"]

    # Vérifier d'abord la configuration.
    with get_connection() as conn:
        configure = examen_configure(conn, exam_id)

    if not configure:
        return {
            "status": "NOT_BOOKABLE",
            "exam": examen,
            "available": False,
            "message": (
                f"L'examen {nom} figure dans notre catalogue, "
                "mais aucun créneau réservable n'est "
                "actuellement configuré pour cet examen."
            ),
        }

    # Vérification d'une date et d'une heure précises.
    if date and heure:
        verification = verifier_disponibilite(
            exam_id,
            date,
            heure
        )

        return {
            "status": verification["status"],
            "exam": examen,
            "available": verification["available"],
            "slot": verification.get("slot"),
            "message": verification.get(
                "message",
                "Disponibilité non confirmée."
            ),
        }

    # Recherche des créneaux pour une date.
    if date:
        creneaux = rechercher_creneaux_par_date(
            exam_id,
            date,
            limite=limite
        )
    else:
        creneaux = rechercher_creneaux(
            exam_id,
            limite=limite
        )

    if not creneaux:
        return {
            "status": "NO_SLOTS",
            "exam": examen,
            "available": False,
            "slots": [],
            "message": (
                f"Aucun créneau disponible n'a été trouvé "
                f"pour {nom} dans la période recherchée."
            ),
        }

    propositions = ", ".join(
        f"le {slot['slot_date']} à {slot['slot_time']}"
        for slot in creneaux
    )

    return {
        "status": "SLOTS_FOUND",
        "exam": examen,
        "available": True,
        "slots": creneaux,
        "message": (
            f"Pour {nom}, les créneaux proposés sont : "
            f"{propositions}. "
            "Souhaitez-vous sélectionner un de ces horaires ?"
        ),
    }


if __name__ == "__main__":

    tests = [
        {
            "question": "IRM du genou droit",
            "entites": {
                "modality": "IRM",
                "anatomy": "genou",
                "laterality": "droit"
            },
        },
        {
            "question": "IRM cardiaque",
            "entites": {
                "modality": "IRM",
                "anatomy": "coeur",
                "laterality": None
            },
        },
        {
            "question": "Radiographie du genou droit en charge",
            "entites": {
                "modality": "Radiographie",
                "anatomy": "genou",
                "laterality": "droit"
            },
        },
    ]

    for test in tests:
        print("\n" + "=" * 65)
        print("QUESTION :", test["question"])

        resultat = consulter_examen(
            entites=test["entites"],
            question=test["question"]
        )

        print("STATUT :", resultat["status"])
        print("MESSAGE :", resultat["message"])
