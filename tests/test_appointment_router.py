
from src.qualification.appointment_router import qualifier_demande


# ============================================================
# MEDCALL-AI - TESTS DU ROUTEUR PRINCIPAL
# ============================================================

TESTS = [
    # 1. NOUVEAUX RENDEZ-VOUS
    ("Je voudrais réserver une IRM", "NEW_APPOINTMENT"),
    ("Je veux prendre un rendez-vous", "NEW_APPOINTMENT"),
    ("Je souhaite fixer un RDV", "NEW_APPOINTMENT"),
    ("Je voudrais programmer un scanner", "NEW_APPOINTMENT"),
    ("Pouvez-vous planifier une échographie ?", "NEW_APPOINTMENT"),
    ("Je cherche un créneau pour une IRM", "NEW_APPOINTMENT"),

    # 2. RENDEZ-VOUS EXISTANTS
    ("Je veux annuler mon rendez-vous", "EXISTING_APPOINTMENT"),
    ("Je voudrais modifier mon rendez-vous", "EXISTING_APPOINTMENT"),
    ("Je souhaite déplacer mon RDV", "EXISTING_APPOINTMENT"),
    ("Pouvez-vous reporter ma réservation ?", "EXISTING_APPOINTMENT"),
    ("Je veux consulter mon rendez-vous", "EXISTING_APPOINTMENT"),
    ("À quelle heure est mon rendez-vous ?", "EXISTING_APPOINTMENT"),
    ("J'ai déjà un rendez-vous", "EXISTING_APPOINTMENT"),
    ("Je voudrais changer la date de mon rendez-vous", "EXISTING_APPOINTMENT"),

    # 3. INFORMATIONS GENERALES
    ("Quels sont vos horaires d'ouverture ?", "GENERAL_INFORMATION"),
    ("Quelle est l'adresse du centre ?", "GENERAL_INFORMATION"),
    ("Quels sont les tarifs ?", "GENERAL_INFORMATION"),
    ("Comment se déroule une IRM ?", "GENERAL_INFORMATION"),
    ("Faut-il être à jeun pour un scanner ?", "GENERAL_INFORMATION"),

    # 4. DEMANDES HORS PERIMETRE
    ("Je voudrais commander une pizza", "HUMAN_TRANSFER"),
    ("Pouvez-vous réserver un billet d'avion ?", "HUMAN_TRANSFER"),
    ("", "HUMAN_TRANSFER"),

    # 5. REPLI SUR XLM-ROBERTA
    (
        "Je cherche une date pour mon examen",
        "NEW_APPOINTMENT",
        "CHECK_AVAILABILITY",
    ),
    (
        "Je voudrais des informations sur cet examen",
        "GENERAL_INFORMATION",
        "EXAM_INFO",
    ),
]


def main():
    reussis = 0
    erreurs = []

    print("\n=== TESTS APPOINTMENT ROUTER ===")

    for index, test in enumerate(TESTS, start=1):
        texte = test[0]
        attendu = test[1]
        intention = test[2] if len(test) == 3 else None

        resultat = qualifier_demande(
            texte,
            intention_detaillee=intention,
        )

        obtenu = resultat["route"]
        ok = obtenu == attendu

        if ok:
            reussis += 1
        else:
            erreurs.append({
                "texte": texte,
                "attendu": attendu,
                "obtenu": obtenu,
                "reason": resultat["reason"],
            })

        print(
            f"{index:02d}/{len(TESTS)} "
            f"{'OK' if ok else 'ERREUR'} | "
            f"{texte!r} | {obtenu}"
        )

    print("\n=== BILAN ===")
    print(f"Tests réussis : {reussis}/{len(TESTS)}")

    if erreurs:
        print("\n=== ERREURS ===")

        for erreur in erreurs:
            print(erreur)

        raise AssertionError(
            f"{len(erreurs)} test(s) échoué(s)."
        )

    print("TOUS LES TESTS ONT REUSSI")


if __name__ == "__main__":
    main()
