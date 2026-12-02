
import csv
from pathlib import Path
from collections import Counter, defaultdict

BASE = Path(__file__).resolve().parents[1]
CATALOGUE = BASE / "data" / "catalogue_examens.csv"

with CATALOGUE.open(
    encoding="utf-8-sig",
    newline=""
) as fichier:
    examens = list(csv.DictReader(fichier))

print("\n=== ANALYSE DU CATALOGUE MEDCALL-AI ===")
print(f"Total examens : {len(examens)}")

# Répartition par modalité
modalites = Counter(e["modalite"] for e in examens)

print("\n1. Répartition par modalité :")
for modalite, nombre in modalites.items():
    print(f"  {modalite} : {nombre}")

# Régions par modalité
regions = defaultdict(set)

for examen in examens:
    regions[examen["modalite"]].add(examen["region"])

print("\n2. Régions anatomiques par modalité :")
for modalite, liste in regions.items():
    print(f"\n{modalite} :")
    for region in sorted(liste):
        print(f"  - {region}")

# Répartition par latéralité
lateralites = Counter(e["lateralite"] for e in examens)

print("\n3. Répartition par latéralité :")
for cote, nombre in lateralites.items():
    print(f"  {cote} : {nombre}")

print("\n4. Examens supplémentaires nécessaires :")
print(f"  Objectif : environ 180")
print(f"  Actuellement : {len(examens)}")
print(f"  Écart indicatif : {max(0, 180 - len(examens))}")

print("\nAnalyse terminée.")
