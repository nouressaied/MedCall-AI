
from src.qualification.intent_resolver import (
    resoudre_intention,
)


def verifier(phrase, prediction, attendu):
    resultat_modele = {
        "intent": prediction,
        "score": 0.85,
        "scores": {},
    }

    resultat = resoudre_intention(
        phrase,
        resultat_modele
    )

    obtenu = resultat["intent"]
    ok = obtenu == attendu

    print("\nPhrase :", phrase)
    print("Modèle :", prediction)
    print("Final :", obtenu)
    print("Décision :", resultat["decision"])
    print("Résultat :", "OK" if ok else "ERREUR")

    assert ok, f"Attendu {attendu}, obtenu {obtenu}"


def main():
    cas = [
        (
            "Can I pay for my MRI with a bank card?",
            "CHECK_AVAILABILITY",
            "GENERAL_INFO",
        ),
        (
            "Can I get an invoice for my examination?",
            "BOOK_APPOINTMENT",
            "GENERAL_INFO",
        ),
        (
            "Do you have a waiting room for families?",
            "CHECK_AVAILABILITY",
            "GENERAL_INFO",
        ),
        (
            "Where exactly is the medical imaging center located?",
            "CHECK_AVAILABILITY",
            "GENERAL_INFO",
        ),
        (
            "Please book an MRI and I will pay by card.",
            "GENERAL_INFO",
            "BOOK_APPOINTMENT",
        ),
        (
            "Is there an MRI slot available tomorrow?",
            "CHECK_AVAILABILITY",
            "CHECK_AVAILABILITY",
        ),
        (
            "What happens during a CT scan?",
            "EXAM_INFO",
            "EXAM_INFO",
        ),
        (
            "What time does reception close?",
            "CHECK_AVAILABILITY",
            "GENERAL_INFO",
        ),
    ]

    for phrase, prediction, attendu in cas:
        verifier(phrase, prediction, attendu)

    print("\n=== TOUS LES TESTS ONT REUSSI ===")


if __name__ == "__main__":
    main()
