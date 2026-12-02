
import csv
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parents[1]
CATALOGUE = BASE / "data" / "catalogue_examens.csv"

with CATALOGUE.open(encoding="utf-8-sig", newline="") as f:
    examens = list(csv.DictReader(f))

colonnes = [
    "exam_id",
    "nom_examen",
    "modalite",
    "region",
    "lateralite",
    "synonymes"
]

erreurs = []

# Vérifier les colonnes et les valeurs obligatoires
for numero, examen in enumerate(examens, start=2):
    for colonne in colonnes:
        if not examen.get(colonne, "").strip():
            erreurs.append(
                f"Ligne {numero} : champ {colonne} vide"
            )

# Vérifier les identifiants
ids = [e["exam_id"] for e in examens]
if len(ids) != len(set(ids)):
    erreurs.append("Identifiants dupliqués")

# Vérifier les noms
noms = [e["nom_examen"].strip().lower() for e in examens]
if len(noms) != len(set(noms)):
    erreurs.append("Noms d'examens dupliqués")

# Vérifier les modalités et latéralités
modalites = {"IRM", "Scanner", "Radiographie", "Échographie"}
lateralites = {"droit", "gauche", "NA"}

for examen in examens:
    if examen["modalite"] not in modalites:
        erreurs.append(f"Modalité inconnue : {examen['exam_id']}")

    if examen["lateralite"] not in lateralites:
        erreurs.append(f"Latéralité incorrecte : {examen['exam_id']}")

# Signaler quelques formulations suspectes
formulations_suspectes = [
    "du main",
    "du épaule",
    "du cheville",
    "du hanche",
    "du avant-bras",
    "du cuisse"
]

avertissements = []

for examen in examens:
    nom = examen["nom_examen"].lower()

    if any(x in nom for x in formulations_suspectes):
        avertissements.append(
            f"{examen['exam_id']} : {examen['nom_examen']}"
        )

print("\n=== VALIDATION DU CATALOGUE ===")
print("Nombre d'examens :", len(examens))
print("Répartition :", dict(Counter(e["modalite"] for e in examens)))
print("Erreurs structurelles :", len(erreurs))
print("Formulations suspectes :", len(avertissements))

for erreur in erreurs:
    print("ERREUR :", erreur)

for avertissement in avertissements:
    print("À VÉRIFIER :", avertissement)

print("\nValidation structurelle terminée.")
print("Une vérification des libellés médicaux reste nécessaire.")

