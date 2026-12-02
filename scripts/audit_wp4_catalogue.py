"""Audit WP4 MedCall-AI, sans LLM ni accès à SQLite.

Utilisation depuis la racine du projet :
    python -m scripts.audit_wp4_catalogue

Évalue :
- 220 noms complets du catalogue, avec extraction et matching ;
- les 4 groupes de paires confondables de même modalité/région/côté ;
- les formulations sans latéralité, qui ne doivent pas conduire à un choix arbitraire.

Produit results/wp4/audit_catalogue.json et details_catalogue.csv.
Ces tests sont des vérifications de couverture, pas une mesure de généralisation.
"""
from __future__ import annotations
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites, normaliser

CATALOGUE = ROOT / "data" / "catalogue_examens.csv"
RESULTATS = ROOT / "results" / "wp4"


def audit():
    with CATALOGUE.open("r", encoding="utf-8-sig", newline="") as f:
        examens = list(csv.DictReader(f))
    RESULTATS.mkdir(parents=True, exist_ok=True)
    details = []
    for examen in examens:
        nom = examen["nom_examen"]
        entites = extraire_entites(nom)
        try:
            resultat = rechercher_examen_par_entites(entites, question=nom)
            statut = resultat.get("status")
            obtenu = (resultat.get("exam") or {}).get("exam_id")
            erreur = None
        except Exception as exc:
            statut, obtenu = "ERROR", None
            erreur = f"{type(exc).__name__}: {exc}"
        correct = statut == "PENDING_CONFIRMATION" and obtenu == examen["exam_id"]
        details.append({
            "exam_id": examen["exam_id"],
            "nom_examen": nom,
            "attendu": examen["exam_id"],
            "obtenu": obtenu or "",
            "statut": statut,
            "correct": correct,
            "modalite_extraite": entites.get("modality") or "",
            "anatomie_extraite": entites.get("anatomy") or "",
            "lateralite_extraite": entites.get("laterality") or "",
            "erreur": erreur or "",
        })
    groupes = defaultdict(list)
    for examen in examens:
        cle = (normaliser(examen["modalite"]),
               normaliser(examen["region"]),
               normaliser(examen["lateralite"]))
        groupes[cle].append(examen)
    confondables = [
        {"signature": list(k),
         "examens": [{"exam_id": e["exam_id"], "nom": e["nom_examen"]}
                     for e in v]}
        for k, v in groupes.items() if len(v) > 1
    ]
    # Sur les examens strictement opposés droit/gauche, omettre le côté ne doit
    # pas produire une confirmation arbitraire.
    groupes_cote = defaultdict(list)
    for examen in examens:
        k = (normaliser(examen["modalite"]), normaliser(examen["region"]))
        groupes_cote[k].append(examen)
    tests_cote = []
    for (mod, reg), groupe in groupes_cote.items():
        cotes = {normaliser(x["lateralite"]) for x in groupe}
        if "droit" in cotes and "gauche" in cotes:
            entites = {"modality": groupe[0]["modalite"],
                       "anatomy": groupe[0]["region"],
                       "laterality": None}
            resultat = rechercher_examen_par_entites(entites)
            statut = resultat.get("status")
            tests_cote.append({
                "modalite": groupe[0]["modalite"],
                "region": groupe[0]["region"],
                "statut": statut,
                "correct": statut != "PENDING_CONFIRMATION",
            })
    csv_file = RESULTATS / "details_catalogue.csv"
    with csv_file.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=details[0].keys())
        w.writeheader()
        w.writerows(details)
    bilan = {
        "catalogue_total": len(examens),
        "match_exact_correct": sum(x["correct"] for x in details),
        "match_exact_rate": round(sum(x["correct"] for x in details)/len(details), 4),
        "types_echecs": dict(Counter(x["statut"] for x in details if not x["correct"])),
        "confusable_groups_same_modality_region_side": confondables,
        "confusable_group_count": len(confondables),
        "laterality_ambiguity_tests": {
            "total": len(tests_cote),
            "safe": sum(x["correct"] for x in tests_cote),
            "details": tests_cote,
        },
        "mode": "READ_ONLY_NO_LLM_NO_SQLITE",
    }
    (RESULTATS / "audit_catalogue.json").write_text(
        json.dumps(bilan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Catalogue : {len(examens)} examens")
    print(f"Noms exacts identifiés : {bilan['match_exact_correct']}/{len(examens)}")
    print(f"Groupes confondables (même modalité/région/côté) : {len(confondables)}")
    print(f"Cas côté manquant sans choix arbitraire : {bilan['laterality_ambiguity_tests']['safe']}/{len(tests_cote)}")
    print(f"Rapport : {RESULTATS / 'audit_catalogue.json'}")
    print(f"Détails : {csv_file}")
    print("Aucune réservation ni annulation effectuée.")


if __name__ == "__main__":
    audit()
