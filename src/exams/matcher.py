
import csv
import re
import unicodedata
from pathlib import Path

from rapidfuzz import fuzz


CATALOGUE = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "catalogue_examens.csv"
)


# ============================================================
# NORMALISATION
# ============================================================

def normaliser(texte):
    texte = str(texte or "").lower().strip()

    texte = "".join(
        c for c in unicodedata.normalize("NFD", texte)
        if unicodedata.category(c) != "Mn"
    )

    texte = re.sub(r"[^\w\s]", " ", texte)

    return " ".join(texte.split())


def normaliser_modalite(texte):
    valeur = normaliser(texte)

    alias = {
        "irm": "irm",
        "imagerie par resonance magnetique": "irm",
        "scanner": "scanner",
        "tdm": "scanner",
        "tomodensitometrie": "scanner",
        "radiographie": "radiographie",
        "radio": "radiographie",
        "echographie": "echographie",
        "echo": "echographie",
    }

    return alias.get(valeur, valeur)


def normaliser_cote(texte):
    valeur = normaliser(texte)

    alias = {
        "droit": "droit",
        "droite": "droit",
        "gauche": "gauche",
        "right": "droit",
        "left": "gauche",
        "bilateral": "bilateral",
        "bilaterale": "bilateral",
        "bilateraux": "bilateral",
        "na": "na",
        "aucun": "na",
    }

    return alias.get(valeur, valeur)


# ============================================================
# CHARGEMENT CATALOGUE
# ============================================================

def charger_examens():
    with CATALOGUE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        return list(csv.DictReader(fichier))


def noms_possibles(examen):
    noms = [examen["nom_examen"]]

    noms.extend(
        synonyme.strip()
        for synonyme in examen.get(
            "synonymes", ""
        ).split("|")
        if synonyme.strip()
    )

    return list(dict.fromkeys(
        normaliser(nom)
        for nom in noms
        if normaliser(nom)
    ))


def contient_expression(texte, expression):
    if not texte or not expression:
        return False

    return bool(re.search(
        rf"(?<!\w){re.escape(expression)}(?!\w)",
        texte
    ))


def formater_candidat(examen, similarite=0):
    return {
        "exam_id": examen["exam_id"],
        "nom_examen": examen["nom_examen"],
        "modalite": examen["modalite"],
        "region": examen["region"],
        "lateralite": examen["lateralite"],
        "similarite": round(float(similarite), 2),
    }


def clarification(candidats, raison):
    candidats = candidats[:10]

    noms = ", ".join(
        candidat["nom_examen"]
        for candidat in candidats[:4]
    )

    return {
        "status": "NEED_CLARIFICATION",
        "reason": raison,
        "match_method": "AMBIGUOUS_CANDIDATES",
        "confidence_level": "AMBIGUOUS",
        "confidence_calibrated": False,
        "requires_confirmation": True,
        "message": (
            "Plusieurs examens correspondent "
            "à votre demande. "
            f"Pouvez-vous préciser lequel : {noms} ?"
        ),
        "candidates": candidats,
    }


def correspondance_unique(examen, similarite=100, match_method="FILTERED_UNIQUE"):
    candidat = formater_candidat(
        examen,
        similarite
    )

    return {
        "status": "PENDING_CONFIRMATION",
        "reason": "UNIQUE_CATALOG_MATCH",
        # Le score historique `similarite` reste pour compatibilite.
        # Il n'est PAS une probabilite de confiance et peut valoir 100
        # lorsque les filtres identifient un seul candidat.
        "match_method": match_method,
        "confidence_level": (
            "EXPLICIT" if match_method in {"EXACT_NAME", "EXPLICIT_NAME"}
            else "FILTERED"
        ),
        "confidence_calibrated": False,
        "requires_confirmation": True,
        "exam": candidat,
        "candidates": [candidat],
        "message": (
            "J'ai identifié l'examen "
            f"{candidat['nom_examen']}. "
            "Est-ce bien celui que vous souhaitez ?"
        ),
    }


# ============================================================
# MATCHER PRINCIPAL
# ============================================================

def rechercher_examen_par_entites(entites, question=None):
    """
    Recherche un examen du catalogue.

    Compatible avec l'ancien appel :
        rechercher_examen_par_entites(entites)

    Nouveau paramètre facultatif :
        question = phrase complète du patient

    En cas d'ambiguïté :
    - Nom complet exact -> correspondance unique.
    - Formulation explicitement précise -> correspondance.
    - Plusieurs possibilités -> clarification.

    Ne valide aucune indication médicale.
    Ne consulte ni ne modifie les réservations.
    """

    entites = entites or {}

    modalite = entites.get("modality")
    anatomie = entites.get("anatomy")
    lateralite = entites.get("laterality")

    expression = (
        question
        or entites.get("question")
        or entites.get("exam_name")
        or entites.get("utterance")
        or ""
    )

    expression_normalisee = normaliser(expression)

    if not modalite:
        return {
            "status": "NEED_CLARIFICATION",
            "reason": "MODALITY_MISSING",
            "message": "Quel type d'examen souhaitez-vous ?",
            "candidates": [],
        }

    if not anatomie:
        return {
            "status": "NEED_CLARIFICATION",
            "reason": "ANATOMY_MISSING",
            "message": (
                "Quelle région anatomique "
                "est concernée ?"
            ),
            "candidates": [],
        }

    examens = charger_examens()

    # 1. Filtrage strict modalité + région.
    candidats = [
        examen
        for examen in examens
        if (
            normaliser_modalite(examen["modalite"])
            == normaliser_modalite(modalite)
            and normaliser(examen["region"])
            == normaliser(anatomie)
        )
    ]

    if not candidats:
        return {
            "status": "NOT_FOUND",
            "reason": "NO_CATALOG_MATCH",
            "message": (
                "Je ne trouve pas cet examen "
                "dans notre catalogue."
            ),
            "candidates": [],
        }

    cote = (
        normaliser_cote(lateralite)
        if lateralite
        else None
    )

    # 2. Si le côté n'est pas précisé,
    # ne jamais le deviner.
    if cote is None:
        avec_cote = [
            examen
            for examen in candidats
            if normaliser_cote(
                examen["lateralite"]
            ) not in ("na", "bilateral")
        ]

        sans_cote = [
            examen
            for examen in candidats
            if normaliser_cote(
                examen["lateralite"]
            ) in ("na", "bilateral")
        ]

        if avec_cote and not sans_cote:
            return {
                "status": "NEED_CLARIFICATION",
                "reason": "LATERALITY_MISSING",
                "message": (
                    "Pouvez-vous préciser "
                    "le côté droit ou gauche ?"
                ),
                "candidates": [],
            }

        # Pas de sélection arbitraire d'un examen
        # bilatéral ou sans côté.
        if avec_cote and sans_cote:
            return clarification(
                [
                    formater_candidat(e)
                    for e in candidats
                ],
                "LATERALITY_AMBIGUOUS"
            )

    # 3. Appliquer la latéralité si précisée.
    if cote:
        candidats = [
            examen
            for examen in candidats
            if normaliser_cote(
                examen["lateralite"]
            ) == cote
        ]
    else:
        candidats = [
            examen
            for examen in candidats
            if normaliser_cote(
                examen["lateralite"]
            ) in ("na", "bilateral")
        ]

    if not candidats:
        return {
            "status": "NOT_FOUND",
            "reason": "LATERALITY_NOT_FOUND",
            "message": (
                "Je ne trouve pas cet examen "
                "avec le côté demandé."
            ),
            "candidates": [],
        }

    # 4. Si un seul examen existe après filtrage.
    if len(candidats) == 1:
        methode = (
            "EXACT_NAME"
            if expression_normalisee in noms_possibles(candidats[0])
            else "EXPLICIT_NAME"
            if any(contient_expression(expression_normalisee, nom)
                   for nom in noms_possibles(candidats[0]))
            else "FILTERED_UNIQUE"
        )
        return correspondance_unique(
            candidats[0], match_method=methode
        )

    # 5. En cas de plusieurs examens,
    # exploiter la formulation complète.
    if expression_normalisee:
        scores_explicites = []

        for examen in candidats:
            expressions = noms_possibles(examen)

            exactes = [
                nom
                for nom in expressions
                if nom == expression_normalisee
            ]

            incluses = [
                nom
                for nom in expressions
                if contient_expression(
                    expression_normalisee,
                    nom
                )
            ]

            if exactes:
                score = (2, max(map(len, exactes)))
            elif incluses:
                score = (1, max(map(len, incluses)))
            else:
                score = (0, 0)

            scores_explicites.append(
                (score, examen)
            )

        meilleur_score = max(
            score
            for score, _ in scores_explicites
        )

        if meilleur_score[0] > 0:
            meilleurs = [
                examen
                for score, examen in scores_explicites
                if score == meilleur_score
            ]

            if len(meilleurs) == 1:
                return correspondance_unique(
                    meilleurs[0],
                    match_method=(
                        "EXACT_NAME" if meilleur_score[0] == 2
                        else "EXPLICIT_NAME"
                    ),
                )

    # 6. RapidFuzz pour classer les suggestions.
    # Ne pas choisir automatiquement sur la
    # seule base d'une similarité approximative.
    expression_reference = (
        expression_normalisee
        or " ".join(
            normaliser(str(valeur))
            for valeur in [modalite, anatomie, cote]
            if valeur
        )
    )

    suggestions = []

    for examen in candidats:
        similarite = max(
            fuzz.token_set_ratio(
                expression_reference,
                nom
            )
            for nom in noms_possibles(examen)
        )

        suggestions.append(
            formater_candidat(
                examen,
                similarite
            )
        )

    suggestions.sort(
        key=lambda item: item["similarite"],
        reverse=True
    )

    return clarification(
        suggestions,
        "MULTIPLE_MATCHES"
    )


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":
    import json

    tests = [
        (
            "IRM du genou droit",
            {
                "modality": "IRM",
                "anatomy": "genou",
                "laterality": "droit"
            }
        ),
        (
            "Radiographie du genou droit",
            {
                "modality": "Radiographie",
                "anatomy": "genou",
                "laterality": "droit"
            }
        ),
        (
            "Radiographie du genou droit en charge",
            {
                "modality": "Radiographie",
                "anatomy": "genou",
                "laterality": "droit"
            }
        ),
        (
            "Scanner thoracique haute résolution",
            {
                "modality": "Scanner",
                "anatomy": "thorax",
                "laterality": None
            }
        ),
        (
            "IRM de la cuisse droite",
            {
                "modality": "IRM",
                "anatomy": "cuisse",
                "laterality": "droit"
            }
        ),
    ]

    for question, entites in tests:
        print("\n" + "=" * 60)
        print("QUESTION :", question)

        resultat = rechercher_examen_par_entites(
            entites,
            question=question
        )

        print(json.dumps(
            resultat,
            ensure_ascii=False,
            indent=2
        ))
