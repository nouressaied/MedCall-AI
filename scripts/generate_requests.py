
import csv
from pathlib import Path
from collections import Counter

# Chemin du dataset
OUTPUT = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "patient_requests.csv"
)

# Phrases annotées par intention
donnees = {
    "nouveau_rdv": [
        "Je voudrais prendre rendez-vous pour une IRM du genou droit",
        "Bonjour, je veux réserver un scanner thoracique",
        "Est-ce possible de prendre rendez-vous pour une échographie ?",
        "Je souhaite faire une radiographie de la cheville gauche",
        "Vous avez une disponibilité pour une IRM cérébrale ?"
    ],

    "rdv_existant": [
        "Je voudrais annuler mon rendez-vous",
        "Pouvez-vous déplacer mon rendez-vous à demain ?",
        "Je souhaite modifier la date de mon examen",
        "J'ai déjà un rendez-vous et je veux le confirmer",
        "Je voudrais connaître l'heure de mon rendez-vous"
    ],

    "information_generale": [
        "Quels sont vos horaires d'ouverture ?",
        "Où se trouve votre centre ?",
        "Quel est votre numéro de téléphone ?",
        "Est-ce que vous êtes ouverts le samedi ?",
        "Comment puis-je vous contacter ?"
    ],

    "autre": [
        "Pouvez-vous interpréter mes résultats médicaux ?",
        "Est-ce que ma maladie est grave ?",
        "Quel examen dois-je faire pour mes douleurs ?",
        "J'ai une urgence médicale, que dois-je faire ?",
        "Je veux parler directement à un responsable"
    ]
}

# Action attendue pour chaque intention
actions = {
    "nouveau_rdv": "continuer",
    "rdv_existant": "continuer",
    "information_generale": "faq",
    "autre": "humain"
}

# Créer le dossier data si nécessaire
OUTPUT.parent.mkdir(parents=True, exist_ok=True)

# Générer le fichier CSV
with OUTPUT.open(
    "w",
    newline="",
    encoding="utf-8-sig"
) as f:

    writer = csv.writer(f)

    writer.writerow([
        "request_id",
        "text",
        "intent",
        "exam_id",
        "expected_action"
    ])

    compteur = 1

    for intention, phrases in donnees.items():
        for phrase in phrases:

            writer.writerow([
                f"R{compteur:03d}",
                phrase,
                intention,
                "",  # À compléter après validation du catalogue
                actions[intention]
            ])

            compteur += 1

# Vérification
with OUTPUT.open(
    "r",
    newline="",
    encoding="utf-8-sig"
) as f:
    lignes = list(csv.DictReader(f))

repartition = Counter(
    ligne["intent"] for ligne in lignes
)

ids = [ligne["request_id"] for ligne in lignes]

print("\n=== DATASET MEDCALL-AI ===")
print(f"Nombre total de phrases : {len(lignes)}")

print("\nRépartition des intentions :")
for intention, nombre in repartition.items():
    print(f"- {intention} : {nombre}")

print(f"\nIdentifiants uniques : {len(ids) == len(set(ids))}")
print(f"Colonnes : {list(lignes[0].keys())}")
print(f"Fichier généré : {OUTPUT}")

print("\nDataset créé avec succès !")
