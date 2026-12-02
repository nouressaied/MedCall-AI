
import csv
from pathlib import Path

# ==========================================
# 1. CHEMIN DU FICHIER CSV
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT = BASE_DIR / "data" / "catalogue_examens.csv"

# ==========================================
# 2. MODALITES ET REGIONS
# ==========================================

modalites = {
    "IRM": [
        "genou", "épaule", "cheville", "poignet",
        "coude", "hanche", "main", "pied",
        "cuisse", "jambe"
    ],
    "Radiographie": [
        "genou", "épaule", "cheville", "poignet",
        "coude", "hanche", "main", "pied",
        "avant-bras", "jambe"
    ],
    "Échographie": [
        "genou", "épaule", "cheville", "poignet",
        "coude", "hanche", "main", "pied"
    ],
    "Scanner": [
        "genou", "épaule", "cheville", "poignet",
        "coude", "hanche", "main", "pied"
    ]
}

# Genre grammatical des régions
regions_feminines = {
    "épaule", "cheville", "hanche",
    "main", "cuisse", "jambe"
}

# Régions nécessitant une apostrophe
regions_apostrophe = {
    "épaule",
    "avant-bras"
}

# ==========================================
# 3. GENERATION DES EXAMENS
# ==========================================

examens = []
compteur = 1

for modalite, regions in modalites.items():

    for region in regions:

        for cote in ["droit", "gauche"]:

            # Adapter l'accord grammatical
            cote_grammatical = cote

            if region in regions_feminines:
                if cote == "droit":
                    cote_grammatical = "droite"

            # Construire le nom de l'examen
            if region in regions_apostrophe:
                nom = (
                    f"{modalite} de l'{region} "
                    f"{cote_grammatical}"
                )

            elif region in regions_feminines:
                nom = (
                    f"{modalite} de la {region} "
                    f"{cote_grammatical}"
                )

            else:
                nom = (
                    f"{modalite} du {region} "
                    f"{cote_grammatical}"
                )

            # Synonyme utilisé pour la recherche
            synonyme = (
                f"{modalite} {region} "
                f"{cote_grammatical}"
            )

            examens.append({
                "exam_id": f"EX{compteur:03d}",
                "nom_examen": nom,
                "modalite": modalite,
                "region": region,
                "lateralite": cote,
                "synonymes": synonyme
            })

            compteur += 1

# ==========================================
# 4. EXAMENS SANS LATERALITE
# ==========================================

examens_generaux = {
    "IRM": [
        ("IRM cérébrale", "cerveau", "IRM cerveau"),
        ("IRM lombaire", "lombaires", "IRM dos"),
        ("IRM cervicale", "cervicales", "IRM cou"),
        ("IRM pelvienne", "pelvis", "IRM bassin"),
        ("IRM abdominale", "abdomen", "IRM abdomen")
    ],

    "Scanner": [
        ("Scanner cérébral", "cerveau", "scanner tête"),
        ("Scanner thoracique", "thorax", "scanner poumons"),
        ("Scanner abdominal", "abdomen", "scanner ventre"),
        ("Scanner pelvien", "pelvis", "scanner bassin"),
        ("Scanner cervical", "cervicales", "scanner cou")
    ],

    "Radiographie": [
        ("Radiographie thoracique", "thorax", "radio thorax"),
        ("Radiographie du bassin", "bassin", "radio bassin"),
        (
            "Radiographie du rachis lombaire",
            "lombaires",
            "radio dos"
        ),
        (
            "Radiographie du rachis cervical",
            "cervicales",
            "radio cou"
        ),
        ("Radiographie abdominale", "abdomen", "radio abdomen")
    ],

    "Échographie": [
        ("Échographie abdominale", "abdomen", "écho ventre"),
        ("Échographie pelvienne", "pelvis", "écho pelvis"),
        (
            "Échographie thyroïdienne",
            "thyroïde",
            "écho thyroïde"
        ),
        ("Échographie rénale", "reins", "écho reins"),
        ("Échographie hépatique", "foie", "écho foie")
    ]
}

for modalite, liste in examens_generaux.items():

    for nom, region, synonymes in liste:

        examens.append({
            "exam_id": f"EX{compteur:03d}",
            "nom_examen": nom,
            "modalite": modalite,
            "region": region,
            "lateralite": "NA",
            "synonymes": synonymes
        })

        compteur += 1

# ==========================================
# 5. CONTROLES DE BASE
# ==========================================

assert len(examens) == 92, "Nombre d'examens inattendu"

ids = [e["exam_id"] for e in examens]
noms = [e["nom_examen"] for e in examens]

assert len(ids) == len(set(ids)), "Identifiants dupliqués"
assert len(noms) == len(set(noms)), "Examens dupliqués"

# ==========================================
# 6. EXPORT CSV
# ==========================================

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

with OUTPUT.open(
    "w",
    newline="",
    encoding="utf-8-sig"
) as fichier:

    writer = csv.DictWriter(
        fichier,
        fieldnames=[
            "exam_id",
            "nom_examen",
            "modalite",
            "region",
            "lateralite",
            "synonymes"
        ]
    )

    writer.writeheader()
    writer.writerows(examens)

# ==========================================
# 7. RESULTATS
# ==========================================

print("\n=== GENERATION DU CATALOGUE ===")
print("Nombre total d'examens :", len(examens))
print("Fichier :", OUTPUT)
print("Generation terminee avec succes !")
