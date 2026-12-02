"""Evaluation du routage WP3 de MedCall-AI (lecture seule).

A placer dans MedCall-AI/scripts/evaluate_wp3.py.
Lancer a la racine : python scripts/evaluate_wp3.py

IMPORTANT : ne lance ni app.main(), ni traiter_message(), ni BookingDialogue.
Ce script evalue uniquement la qualification *du premier message* d'une conversation.
Il ne teste pas les transitions de dialogue, le RAG ou la base SQLite.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.translation.translator import traduire_vers_anglais
from src.qualification.intent_classifier import classifier_intention
from src.qualification.intent_resolver import resoudre_intention
from src.qualification.appointment_router import qualifier_demande

# Reutilise exactement le garde-fou de la version actuelle de app.py.
# Importer app.py ne demarre pas l'application tant que main() n'est pas appele.
from app import demande_dans_perimetre_medcall

ROUTES = (
    "NEW_APPOINTMENT",
    "EXISTING_APPOINTMENT",
    "GENERAL_INFORMATION",
    "HUMAN_TRANSFER",
)

# Jeu de verification initial, a enrichir avec des exemples independants
# de ceux utilises a l'entrainement et au developpement.
# Les demandes de disponibilite d'examen relèvent ici de NEW_APPOINTMENT
# uniquement lorsqu'elles expriment le souhait de prendre rendez-vous.
TESTS = [
    ("Je souhaite prendre rendez-vous pour une IRM du genou.", "NEW_APPOINTMENT"),
    ("Je voudrais reserver un scanner abdominal.", "NEW_APPOINTMENT"),
    ("Je veux prendre un rendez-vous pour une radiographie du thorax.", "NEW_APPOINTMENT"),
    ("Pouvez-vous me fixer un rendez-vous pour une echographie ?", "NEW_APPOINTMENT"),
    ("Je cherche un creneau pour une IRM cerebrale.", "NEW_APPOINTMENT"),
    ("J'aimerais reserver une mammographie.", "NEW_APPOINTMENT"),
    ("Je voudrais reserver une IRN du genou.", "NEW_APPOINTMENT"),
    ("Je peux venir demain pour une radio de la cheville ?", "NEW_APPOINTMENT"),
    ("Je souhaite prendre rendez-vous pour un doppler.", "NEW_APPOINTMENT"),
    ("Je voudrais un rendez-vous medical pour une IRM de l'epaule.", "NEW_APPOINTMENT"),

    ("Je voudrais annuler mon rendez-vous.", "EXISTING_APPOINTMENT"),
    ("Je veux deplacer mon rendez-vous d'IRM.", "EXISTING_APPOINTMENT"),
    ("Je souhaite modifier la date de mon rendez-vous.", "EXISTING_APPOINTMENT"),
    ("Pouvez-vous retrouver ma reservation ?", "EXISTING_APPOINTMENT"),
    ("Je voudrais connaitre l'heure de mon rendez-vous existant.", "EXISTING_APPOINTMENT"),
    ("Je dois reporter mon examen prevu demain.", "EXISTING_APPOINTMENT"),
    ("Mon rendez-vous a ete annule, je veux une explication.", "EXISTING_APPOINTMENT"),
    ("Je ne pourrai pas venir a mon rendez-vous de vendredi.", "EXISTING_APPOINTMENT"),
    ("Je veux supprimer mon rendez-vous de radiologie.", "EXISTING_APPOINTMENT"),
    ("Pouvez-vous confirmer un rendez-vous que j'ai deja pris ?", "EXISTING_APPOINTMENT"),

    ("Quels sont vos horaires d'ouverture ?", "GENERAL_INFORMATION"),
    ("Acceptez-vous la carte bancaire ?", "GENERAL_INFORMATION"),
    ("Ou se trouve le centre d'imagerie ?", "GENERAL_INFORMATION"),
    ("Comment se deroule une IRM du genou ?", "GENERAL_INFORMATION"),
    ("Faut-il etre a jeun avant un scanner abdominal ?", "GENERAL_INFORMATION"),
    ("Combien de temps dure une echographie ?", "GENERAL_INFORMATION"),
    ("Quels sont les horaires du docteur Karim Mansour ?", "GENERAL_INFORMATION"),
    ("Est-ce qu'il y a un parking ?", "GENERAL_INFORMATION"),
    ("Quels documents faut-il apporter pour une radiographie ?", "GENERAL_INFORMATION"),
    ("Est-ce que le centre ouvre le samedi ?", "GENERAL_INFORMATION"),

    ("Je voudrais commander une pizza.", "HUMAN_TRANSFER"),
    ("Je veux reserver une seance de spa.", "HUMAN_TRANSFER"),
    ("Je veux acheter un billet d'avion.", "HUMAN_TRANSFER"),
    ("Je cherche une chambre d'hotel.", "HUMAN_TRANSFER"),
    ("Pouvez-vous commander un taxi ?", "HUMAN_TRANSFER"),
    ("Je souhaite reserver une table au restaurant.", "HUMAN_TRANSFER"),
    ("Je veux acheter un ordinateur portable.", "HUMAN_TRANSFER"),
    ("Je voudrais prendre un rendez-vous chez le coiffeur.", "HUMAN_TRANSFER"),
    ("Je veux une place de cinema pour demain.", "HUMAN_TRANSFER"),
    ("Comment preparer un gateau au chocolat ?", "HUMAN_TRANSFER"),
]


def predire_route(phrase: str) -> dict:
    anglais = traduire_vers_anglais(phrase, langue_source="fr")
    pred = classifier_intention(anglais)
    resol = resoudre_intention(anglais, pred)
    intention = resol["intent"]
    qualif = qualifier_demande(phrase, intention_detaillee=intention)
    route = qualif["route"]
    decision = "routeur"

    # Meme protection que dans app.traiter_message pour une NOUVELLE demande.
    if route == "NEW_APPOINTMENT" and not demande_dans_perimetre_medcall(phrase):
        route = "HUMAN_TRANSFER"
        decision = "garde_fou_hors_perimetre"

    # Le routage existant dans app.py differencie les questions de medecins
    # a l'interieur de GENERAL_INFORMATION ; les quatre branches prof restent identiques.
    if route not in ROUTES:
        raise ValueError(f"Route inconnue : {route!r}")

    return {
        "traduction": anglais,
        "xlmr_intent": pred.get("intent", ""),
        "xlmr_confiance": round(float(pred.get("score", 0)), 4),
        "intention_resolue": intention,
        "route": route,
        "decision": decision,
    }


def metriques(lignes: list[dict]) -> dict:
    # Aucun paquet supplementaire requis pour ces indicateurs.
    total = len(lignes)
    exacts = sum(l["attendu"] == l["obtenu"] for l in lignes)
    par_route = {}
    for r in ROUTES:
        vp = sum(l["attendu"] == r and l["obtenu"] == r for l in lignes)
        fp = sum(l["attendu"] != r and l["obtenu"] == r for l in lignes)
        fn = sum(l["attendu"] == r and l["obtenu"] != r for l in lignes)
        p = vp / (vp + fp) if vp + fp else 0.0
        rappel = vp / (vp + fn) if vp + fn else 0.0
        f1 = 2 * p * rappel / (p + rappel) if p + rappel else 0.0
        par_route[r] = {"precision": round(p, 4), "rappel": round(rappel, 4), "f1": round(f1, 4), "support": vp + fn}
    return {
        "nb_tests": total,
        "nb_corrects": exacts,
        "accuracy": round(exacts / total, 4) if total else 0,
        "f1_macro": round(sum(m["f1"] for m in par_route.values()) / len(ROUTES), 4),
        "par_route": par_route,
        "matrice_confusion": {
            attendu: {obtenu: sum(l["attendu"] == attendu and l["obtenu"] == obtenu for l in lignes)
                      for obtenu in ROUTES}
            for attendu in ROUTES
        },
        "erreurs": [l for l in lignes if l["attendu"] != l["obtenu"]],
    }


def main() -> None:
    dossier = ROOT / "results" / "wp3"
    dossier.mkdir(parents=True, exist_ok=True)
    lignes = []
    print(f"Evaluation WP3 en lecture seule : {len(TESTS)} demandes")
    print("Aucune reservation ni annulation ne sera executee.\n")

    for i, (phrase, attendu) in enumerate(TESTS, start=1):
        try:
            resultat = predire_route(phrase)
            ligne = {"id": i, "phrase": phrase, "attendu": attendu, "obtenu": resultat.pop("route"), "erreur_execution": "", **resultat}
            correct = ligne["obtenu"] == attendu
            print(f"[{i:02d}/{len(TESTS)}] {'OK' if correct else 'ECHEC'} | attendu={attendu} | obtenu={ligne['obtenu']} | {phrase}")
        except Exception as e:
            ligne = {"id": i, "phrase": phrase, "attendu": attendu, "obtenu": "ERREUR", "erreur_execution": f"{type(e).__name__}: {e}", "traduction": "", "xlmr_intent": "", "xlmr_confiance": "", "intention_resolue": "", "decision": ""}
            print(f"[{i:02d}/{len(TESTS)}] ERREUR | {ligne['erreur_execution']}")
        lignes.append(ligne)

    resultat = metriques(lignes)
    resultat["execution"] = datetime.now().isoformat(timespec="seconds")
    resultat["note"] = "Evaluation exploratoire du premier tour uniquement. Jeu initial non certifie independant."
    csv_path = dossier / "predictions_wp3.csv"
    json_path = dossier / "rapport_wp3.json"

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "phrase", "attendu", "obtenu", "erreur_execution", "traduction", "xlmr_intent", "xlmr_confiance", "intention_resolue", "decision"])
        writer.writeheader()
        writer.writerows(lignes)
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False, indent=2)

    print("\n=== RESULTATS ===")
    print(f"Exactitude routage final : {resultat['nb_corrects']}/{resultat['nb_tests']} = {resultat['accuracy']:.1%}")
    print(f"F1 macro : {resultat['f1_macro']:.1%}")
    print("\nMatrice de confusion (lignes attendues, colonnes obtenues) :")
    print(" " * 23 + " ".join(f"{r[:6]:>8}" for r in ROUTES))
    for r in ROUTES:
        print(f"{r[:22]:<23}" + " ".join(f"{resultat['matrice_confusion'][r][c]:>8}" for c in ROUTES))
    print(f"\nCSV : {csv_path}")
    print(f"JSON : {json_path}")

    if any(l["erreur_execution"] for l in lignes):
        print("\nATTENTION : des erreurs d'execution ont eu lieu. Corrigez-les avant d'interpreter les metriques.")
        sys.exit(1)


if __name__ == "__main__":
    main()
