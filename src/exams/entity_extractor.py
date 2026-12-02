
"""MedCall-AI — Extraction des entités médicales.

Fonctionnalités :
- Reconnaissance français / anglais.
- Utilisation du catalogue de 220 examens.
- Extraction modalité, anatomie, latéralité.
- Extraction date et heure.
- Reconnaissance des noms exacts et synonymes.
- Aucune modification de SQLite.
"""

import csv
import re
import unicodedata

from functools import lru_cache
from pathlib import Path

from src.exams.datetime_extractor import extraire_date_heure


CATALOGUE = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "catalogue_examens.csv"
)


MODALITIES = {
    "IRM": [
        "irm",
        "mri",
        "magnetic resonance imaging",
        # MEDCALL_WP4_NORMALIZATION_V2
        "i r m",
        "imagerie par resonance magnetique",
    ],
    "Scanner": [
        "scanner",
        "ct",
        "ct scan",
        "computed tomography",
        "tomodensitometrie",
        "tdm",
    ],
    "Radiographie": [
        "radiographie",
        "radio",
        "x-ray",
        "xray",
        "radiograhie",
    ],
    "Échographie": [
        "echographie",
        "ultrasound",
        "sonography",
        "echo",
    ],
}


ANATOMIES = {
    "genou": ["genou", "knee"],
    "épaule": ["epaule", "shoulder"],
    "cheville": ["cheville", "ankle"],
    "thorax": ["thorax", "chest", "thoracique"],
    "cerveau": [
        "cerveau",
        "brain",
        "cerebral",
        "cerebrale",
        "encephale",
    ],
    "abdomen": [
        "abdomen",
        "abdominal",
        "abdominale",
    ],
    "coude": ["coude", "elbow"],
    "poignet": ["poignet", "wrist"],
    "hanche": ["hanche", "hip"],
    "pied": ["pied", "foot"],
    "coeur": [
        "coeur",
        "cardiaque",
        "heart",
    ],
    "cuisse": ["cuisse", "thigh"],
    "rachis": ["rachis", "spine"],
    "crâne": ["crane", "skull"],
    "bassin": ["bassin", "pelvis"],
}


LATERALITIES = {
    "droite": ["droit", "droite", "right"],
    "gauche": ["gauche", "left"],
    "bilatérale": [
        "bilateral",
        "bilaterale",
        "bilateraux",
        "both sides",
    ],
}


def normaliser(texte):
    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize(
            "NFD", texte
        )
        if unicodedata.category(caractere) != "Mn"
    )

    texte = re.sub(r"[^\w\s]", " ", texte)

    return " ".join(texte.split())


def contient_expression(texte, expression):
    expression = normaliser(expression)

    if not expression:
        return False

    return bool(
        re.search(
            rf"(?<!\w){re.escape(expression)}(?!\w)",
            texte,
        )
    )


def detecter_valeur(texte, dictionnaire):
    correspondances = []

    for valeur, mots in dictionnaire.items():
        for mot in mots:
            if contient_expression(texte, mot):
                correspondances.append(valeur)
                break

    uniques = list(dict.fromkeys(correspondances))

    if len(uniques) == 1:
        return uniques[0]

    return None


@lru_cache(maxsize=1)
def charger_catalogue():
    with CATALOGUE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as fichier:
        return list(csv.DictReader(fichier))


def modalite_canonique(valeur):
    valeur_norm = normaliser(valeur)

    for modalite, alias in MODALITIES.items():
        if valeur_norm == normaliser(modalite):
            return modalite

        if any(
            valeur_norm == normaliser(nom)
            for nom in alias
        ):
            return modalite

    return valeur


def region_canonique(region):
    """Récupère l'orthographe exacte présente dans le CSV."""

    valeur_norm = normaliser(region)

    regions = {
        normaliser(examen["region"]):
        examen["region"]
        for examen in charger_catalogue()
    }

    if valeur_norm in regions:
        return regions[valeur_norm]

    for region_reference, alias in ANATOMIES.items():
        variantes = [
            region_reference,
            *alias
        ]

        if any(
            normaliser(v) == valeur_norm
            for v in variantes
        ):
            reference = normaliser(region_reference)

            if reference in regions:
                return regions[reference]

    return region


def rechercher_examen_dans_phrase(texte):
    """
    Repère un nom ou synonyme explicitement présent
    dans la phrase du patient.

    Préfère l'expression la plus longue.
    Ne tranche pas si les meilleures correspondances
    désignent des régions ou modalités différentes.
    """

    texte_norm = normaliser(texte)
    resultats = []

    for examen in charger_catalogue():
        expressions = [
            examen["nom_examen"],
            *examen.get("synonymes", "").split("|")
        ]

        for expression in expressions:
            expression_norm = normaliser(expression)

            # Éviter les synonymes courts ou génériques. Exception :
            # certains NOMS OFFICIELS monosyllabiques du catalogue sont
            # des examens autonomes (Coroscanner, Uroscanner).
            # On ne rend PAS tous les synonymes à un mot admissibles.
            nom_officiel = normaliser(examen["nom_examen"])
            examen_compose_officiel = (
                expression_norm == nom_officiel
                and expression_norm in {"coroscanner", "uroscanner"}
            )
            if not examen_compose_officiel and (
                len(expression_norm) < 6
                or len(expression_norm.split()) < 2
            ):
                continue

            if contient_expression(
                texte_norm,
                expression_norm
            ):
                resultats.append(
                    (
                        len(expression_norm),
                        examen
                    )
                )

    if not resultats:
        return None

    longueur_max = max(
        longueur
        for longueur, _ in resultats
    )

    meilleurs = [
        examen
        for longueur, examen in resultats
        if longueur == longueur_max
    ]

    # Supprimer les examens répétés à cause des synonymes.
    meilleurs = list({
        examen["exam_id"]: examen
        for examen in meilleurs
    }.values())

    signatures = {
        (
            normaliser(examen["modalite"]),
            normaliser(examen["region"]),
            normaliser(examen["lateralite"])
        )
        for examen in meilleurs
    }

    if len(signatures) != 1:
        return None

    return meilleurs[0]


def detecter_region_catalogue(texte):
    """Reconnaît les régions définies dans le CSV."""

    texte_norm = normaliser(texte)

    regions = {
        examen["region"]
        for examen in charger_catalogue()
    }

    correspondances = []

    for region in regions:
        if contient_expression(
            texte_norm,
            region
        ):
            correspondances.append(region)

    if len(correspondances) == 1:
        return correspondances[0]

    return None


def extraire_entites(texte):
    """
    Extrait les informations sans réserver de rendez-vous.

    Sortie compatible avec ConversationMemory :
    modality, anatomy, laterality, date, time.
    """

    texte_norm = normaliser(texte)

    modalite = detecter_valeur(
        texte_norm,
        MODALITIES
    )

    anatomie = detecter_valeur(
        texte_norm,
        ANATOMIES
    )

    lateralite = detecter_valeur(
        texte_norm,
        LATERALITIES
    )

    # Reconnaissance à partir du catalogue réel du projet.
    examen_catalogue = rechercher_examen_dans_phrase(
        texte
    )

    if examen_catalogue:
        modalite = modalite_canonique(
            examen_catalogue["modalite"]
        )

        anatomie = examen_catalogue["region"]

        cote_catalogue = normaliser(
            examen_catalogue["lateralite"]
        )

        if cote_catalogue in ("droit", "droite"):
            lateralite = "droite"

        elif cote_catalogue == "gauche":
            lateralite = "gauche"

        elif cote_catalogue.startswith("bilateral"):
            lateralite = "bilatérale"

    # Sinon, rechercher les régions présentes dans le CSV.
    if anatomie is None:
        anatomie = detecter_region_catalogue(texte)

    if anatomie is not None:
        anatomie = region_canonique(anatomie)

    date_heure = extraire_date_heure(texte) or {}

    return {
        "modality": modalite,
        "anatomy": anatomie,
        "laterality": lateralite,
        "date": date_heure.get("date"),
        "time": date_heure.get("time"),
    }


if __name__ == "__main__":
    exemples = [
        "Je voudrais une IRM du genou droit.",
        "Je souhaite réserver une IRM cardiaque.",
        "Avez-vous un scanner thoracique haute résolution ?",
        "Je voudrais une radiographie du genou droit en charge.",
        "Comment se déroule une IRM cérébrale ?",
        "I need an MRI of my right knee.",
    ]

    for phrase in exemples:
        print("\nQUESTION :", phrase)
        print("ENTITÉS :", extraire_entites(phrase))
