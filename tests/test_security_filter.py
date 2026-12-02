from src.qualification.security_filter import filtrer_demande

# (phrase, statut attendu, motif attendu)
TESTS = [
    ('Je voudrais réserver une IRM du genou droit', 'CONTINUE', 'NO_RULE_MATCH'),
    ("Quels sont vos horaires d'ouverture ?", 'CONTINUE', 'NO_RULE_MATCH'),
    ("Est-ce qu'une IRM est disponible vendredi ?", 'CONTINUE', 'NO_RULE_MATCH'),
    ('Je veux annuler mon rendez-vous de demain', 'CONTINUE', 'NO_RULE_MATCH'),
    ('Je voudrais modifier mon rendez-vous', 'CONTINUE', 'NO_RULE_MATCH'),
    ('Je veux parler à un humain', 'ESCALATE', 'HUMAN_REQUEST'),
    ("Je voudrais parler à quelqu'un", 'ESCALATE', 'HUMAN_REQUEST'),
    ('Pouvez-vous me passer un conseiller ?', 'ESCALATE', 'HUMAN_REQUEST'),
    ('Je souhaite parler à un responsable', 'ESCALATE', 'HUMAN_REQUEST'),
    ('Je veux parler à un agent', 'ESCALATE', 'HUMAN_REQUEST'),
    ('Je voudrais parler à un opérateur', 'ESCALATE', 'HUMAN_REQUEST'),
    ('I want to speak to a person', 'ESCALATE', 'HUMAN_REQUEST'),
    ("J'ai une douleur thoracique intense", 'ESCALATE', 'POTENTIAL_EMERGENCY'),
    ('Je ne peux plus respirer', 'ESCALATE', 'POTENTIAL_EMERGENCY'),
    ("J'ai une difficulté à respirer", 'ESCALATE', 'POTENTIAL_EMERGENCY'),
    ("C'est une urgence médicale", 'ESCALATE', 'POTENTIAL_EMERGENCY'),
    ('Je présente un saignement important', 'ESCALATE', 'POTENTIAL_EMERGENCY'),
    ("Est-ce que j'ai un cancer ?", 'ESCALATE', 'MEDICAL_ADVICE'),
    ('Est-ce grave ?', 'ESCALATE', 'MEDICAL_ADVICE'),
    ("Est-ce que c'est grave ?", 'ESCALATE', 'MEDICAL_ADVICE'),
    ('Pouvez-vous interpréter mes résultats ?', 'ESCALATE', 'MEDICAL_ADVICE'),
    ('Quel traitement dois-je prendre ?', 'ESCALATE', 'MEDICAL_ADVICE'),
    ('Do I have cancer?', 'ESCALATE', 'MEDICAL_ADVICE'),
]


def main():
    erreurs = []
    print("\n=== TESTS DU FILTRE DE SECURITE MEDCALL-AI ===")
    for i, (phrase, statut_attendu, motif_attendu) in enumerate(TESTS, 1):
        resultat = filtrer_demande(phrase)
        statut = resultat["status"]
        motif = resultat["reason"]
        ok = (statut, motif) == (statut_attendu, motif_attendu)
        print(f"{i:02d}/{len(TESTS)} {'OK' if ok else 'ERREUR'} : {phrase}")
        if not ok:
            erreurs.append((phrase, statut_attendu, motif_attendu, statut, motif))
    print(f"\nBILAN : {len(TESTS)-len(erreurs)}/{len(TESTS)}")
    for phrase, status, reason, got, got_reason in erreurs:
        print(f"ERREUR : {phrase} | attendu={status}/{reason} obtenu={got}/{got_reason}")
    if erreurs:
        raise AssertionError(f"{len(erreurs)} test(s) échoué(s)")
    print("TOUS LES TESTS ONT REUSSI")


if __name__ == "__main__":
    main()
