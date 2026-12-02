
import re
import unicodedata

from functools import lru_cache
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[2]

DOCUMENT_PATH = (
    BASE_DIR
    / "data"
    / "documents"
    / "doctors_info"
    / "medecins.txt"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)

SECTION_BONUS = 0.25


# ============================================================
# NORMALISATION
# ============================================================

def normaliser(texte):
    """Minuscule, suppression des accents et espaces multiples."""

    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    return " ".join(texte.split())


# ============================================================
# DETECTION DE LA RUBRIQUE
# ============================================================

def identifier_rubrique_medecins(question):
    """
    Détecte le sujet principal de la question.

    Cette détection complète la recherche sémantique.
    """

    q = normaliser(question)

    regles = [
        (
            "PRISE DE RENDEZ-VOUS",
            r"\b(prendre|reserver|reservation|fixer)\b.*"
            r"\b(rendez[\s-]?vous|rdv|creneau)\b"
        ),
        (
            "DISPONIBILITES DES MEDECINS",
            r"\b(disponib\w*|libre\w*|absen\w*|"
            r"occupe\w*|present\w*)\b"
        ),
        (
            "HORAIRES DES MEDECINS",
            r"\b(horaires?|travaille\w*|"
            r"planning|jours? de travail)\b"
        ),
        (
            "INFORMATIONS MEDICALES",
            r"\b(role|radiologue\w*|"
            r"diagnostic|interpret\w*)\b"
        ),
        (
            "SERVICE DE RADIOLOGIE",
            r"\b(service de radiologie|"
            r"equipe medicale)\b"
        ),
    ]

    for rubrique, motif in regles:
        if re.search(motif, q):
            return rubrique

    return None


# ============================================================
# CHARGEMENT ET CHUNKING DU DOCUMENT
# ============================================================

@lru_cache(maxsize=1)
def charger_documents_medecins():
    """
    Charge le document des médecins.

    Découpe uniquement les rubriques numérotées
    et ignore le titre général.

    Le modèle et les embeddings restent en mémoire
    pour éviter de les recalculer à chaque question.
    """

    if not DOCUMENT_PATH.is_file():
        raise FileNotFoundError(
            f"Document introuvable : {DOCUMENT_PATH}"
        )

    texte = DOCUMENT_PATH.read_text(
        encoding="utf-8-sig"
    ).strip()

    sections = re.split(
        r"(?m)(?=^\d+\.\s+[A-ZÀ-Ÿ][^\n]*$)",
        texte
    )

    chunks = []

    for section in sections:
        section = section.strip()

        if not section:
            continue

        lignes = section.splitlines()
        titre = lignes[0].strip()

        # Ignore l'introduction non numérotée.
        if not re.match(r"^\d+\.\s+", titre):
            continue

        chunks.append({
            "chunk_id": f"doctor_{len(chunks) + 1:03d}",
            "section": titre,
            "source": DOCUMENT_PATH.name,
            "text": section
        })

    if not chunks:
        raise ValueError(
            "Aucune rubrique médicale trouvée "
            "dans medecins.txt."
        )

    modele = SentenceTransformer(MODEL_NAME)

    embeddings = modele.encode(
        [chunk["text"] for chunk in chunks],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )

    return modele, chunks, embeddings


# ============================================================
# RECHERCHE SEMANTIQUE + BONUS
# ============================================================

def rechercher_passages_medecins(question, top_k=3):
    """
    Recherche les passages pertinents.

    Score de classement :
        similarité cosinus + bonus de rubrique.

    Le bonus ne représente pas une probabilité.
    """

    if not str(question or "").strip():
        return []

    modele, chunks, embeddings = (
        charger_documents_medecins()
    )

    vecteur_question = modele.encode(
        [str(question)],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )[0]

    scores = embeddings @ vecteur_question

    rubrique_attendue = identifier_rubrique_medecins(
        question
    )

    resultats = []

    for indice, chunk in enumerate(chunks):
        similarite = float(scores[indice])

        bonus = 0.0

        if rubrique_attendue:
            if (
                normaliser(rubrique_attendue)
                in normaliser(chunk["section"])
            ):
                bonus = SECTION_BONUS

        score_final = similarite + bonus

        resultats.append({
            "chunk_id": chunk["chunk_id"],
            "section": chunk["section"],
            "source": chunk["source"],
            "text": chunk["text"],
            "similarity": round(similarite, 4),
            "section_bonus": round(bonus, 4),
            "ranking_score": round(score_final, 4)
        })

    resultats.sort(
        key=lambda item: item["ranking_score"],
        reverse=True
    )

    limite = max(
        1,
        min(int(top_k), len(resultats))
    )

    return resultats[:limite]


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":

    questions = [
        "Quels sont les horaires des médecins ?",
        "Comment vérifier si un médecin est disponible ?",
        "Comment prendre rendez-vous avec un médecin ?",
        "Quel est le rôle des radiologues ?",
        "Est-ce qu'un médecin peut être absent ?"
    ]

    print("\n=== MEDCALL-AI : RAG MEDECINS ===")

    _, chunks, embeddings = charger_documents_medecins()

    print("\nNombre de chunks :", len(chunks))
    print("Nombre de vecteurs :", len(embeddings))
    print("Dimension :", embeddings.shape[1])

    for question in questions:

        print("\n" + "=" * 65)
        print("QUESTION :", question)

        resultats = rechercher_passages_medecins(
            question=question,
            top_k=3
        )

        for rang, resultat in enumerate(
            resultats,
            start=1
        ):
            print(
                f"\nTOP {rang} :",
                resultat["section"]
            )

            print(
                "Similarité cosinus :",
                resultat["similarity"]
            )

            print(
                "Bonus de rubrique :",
                resultat["section_bonus"]
            )

            print(
                "Score de classement :",
                resultat["ranking_score"]
            )

        if resultats:
            print("\nPASSAGE LE PLUS PERTINENT :")
            print(resultats[0]["text"])
