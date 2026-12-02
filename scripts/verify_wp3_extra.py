"""WP3: tests supplémentaires sans LLM, RAG ni écriture SQLite.
À placer dans scripts/verify_wp3_extra.py et lancer depuis la racine du projet.
Teste le routeur avec des intentions détaillées simulées, PAS l'ensemble du pipeline.
"""
from src.qualification.appointment_router import qualifier_demande

TESTS = [
    ("Je souhaite consulter les horaires du centre", "GENERAL_INFORMATION", "GENERAL_INFO"),
    ("Je dois reporter mon scanner prévu demain", "EXISTING_APPOINTMENT", "BOOK_APPOINTMENT"),
    ("Je ne peux pas venir pour mon IRM prévue lundi", "EXISTING_APPOINTMENT", "BOOK_APPOINTMENT"),
    ("Comment fonctionne une IRM après un accident de taxi ?", "GENERAL_INFORMATION", "EXAM_INFO"),
    ("Je veux réserver une chambre d'hôpital", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ("Quel médecin est disponible vendredi ?", "GENERAL_INFORMATION", "CHECK_AVAILABILITY"),
    ("Je veux réserver une chambre dans une clinique", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ("Aidez-moi à acheter des médicaments", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ("Je veux un rendez-vous chez un dentiste", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ("Je veux prendre un rendez vous pour une IRM", "NEW_APPOINTMENT", "BOOK_APPOINTMENT"),
    ("Je souhaite décaler ma radiographie prévue lundi", "EXISTING_APPOINTMENT", "BOOK_APPOINTMENT"),
    ("Je voudrais renouveler mon ordonnance", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ("Quels documents apporter avant mon scanner ?", "GENERAL_INFORMATION", "GENERAL_INFO"),
    ("Je souhaite consulter mon compte bancaire", "HUMAN_TRANSFER", "GENERAL_INFO"),
]

if __name__ == "__main__":
    n = 0
    for phrase, attendu, intention in TESTS:
        obtenu = qualifier_demande(phrase, intention_detaillee=intention)["route"]
        ok = attendu == obtenu
        n += ok
        print(f"{'OK' if ok else 'ECHEC'} | {attendu} | {obtenu} | {phrase}")
    print(f"\nRoutage WP3 : {n}/{len(TESTS)} nouveaux cas. Aucun accès SQLite.")
    if n != len(TESTS):
        raise SystemExit(1)
