
import json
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

INDEX_DIR = (
    BASE_DIR / "data" / "vector_store" / "general_info"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)

SECTION_BONUS = 0.35


# ============================================================
# CHARGEMENT DU RETRIEVER
# ============================================================

@lru_cache(maxsize=1)
def charger_retriever():
    """
    Charge une seule fois :
    - Le modèle multilingue.
    - Les embeddings.
    - Les métadonnées.
    - La configuration de l'index.
    """

    embeddings_file = INDEX_DIR / "embeddings.npy"
    metadata_file = INDEX_DIR / "metadata.json"
    config_file = INDEX_DIR / "config.json"

    fichiers = [
        embeddings_file,
        metadata_file,
        config_file
    ]

    if not all(f.is_file() for f in fichiers):
        raise FileNotFoundError(
            "Index GENERAL_INFO introuvable. "
            "Exécutez general_loader puis general_embeddings."
        )

    embeddings = np.load(
        embeddings_file,
        allow_pickle=False
    )

    metadata = json.loads(
        metadata_file.read_text(encoding="utf-8")
    )

    config = json.loads(
        config_file.read_text(encoding="utf-8")
    )

    if len(metadata) != len(embeddings):
        raise ValueError(
            "Incohérence entre le nombre de chunks "
            "et le nombre de vecteurs."
        )

    if embeddings.ndim != 2:
        raise ValueError(
            "La matrice des embeddings doit être en 2D."
        )

    if embeddings.shape[1] != 384:
        raise ValueError(
            "Dimension incorrecte des embeddings."
        )

    if config.get("model_name") != MODEL_NAME:
        raise ValueError(
            "Le modèle utilisé ne correspond pas "
            "à celui de l'index."
        )

    modele = SentenceTransformer(MODEL_NAME)

    return modele, embeddings, metadata


# ============================================================
# NORMALISATION DU TEXTE
# ============================================================

def normaliser_question(texte):
    """
    Normalise les accents et la casse.

    Exemples :
    - "Coûte" devient "coute".
    - "Téléphone" devient "telephone".
    """

    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize(
            "NFD",
            texte
        )
        if unicodedata.category(caractere) != "Mn"
    )

    texte = re.sub(r"\s+", " ", texte)

    return texte.strip()


# ============================================================
# IDENTIFICATION DE RUBRIQUE
# ============================================================

def identifier_rubrique_generale(question):
    """
    Identifie une rubrique administrative
    à partir de mots-clés présents dans la question.

    Cette fonction complète la recherche sémantique.
    Elle ne remplace pas les embeddings.
    """

    question = normaliser_question(question)

    regles = [
        # ----------------------------------------------------
        # TARIFS ET PAIEMENTS
        # ----------------------------------------------------
        (
            "TARIFS ET MOYENS DE PAIEMENT",
            r"\b("
            r"tarif\w*|"
            r"prix|"
            r"cout\w*|"
            r"payer|"
            r"paiement\w*|"
            r"bancaire\w*|"
            r"carte\w*|"
            r"espece\w*|"
            r"cheque\w*|"
            r"rembours\w*|"
            r"cnam|"
            r"assurance\w*"
            r")\b"
        ),

        # ----------------------------------------------------
        # DOCUMENTS ADMINISTRATIFS
        # ----------------------------------------------------
        (
            "DOCUMENTS A APPORTER",
            r"\b("
            r"document\w*|"
            r"papier\w*|"
            r"ordonnance\w*|"
            r"identite|"
            r"dossier\w*|"
            r"compte rendu\w*"
            r")\b"
        ),

        # ----------------------------------------------------
        # ARRIVEE ET RETARD
        # ----------------------------------------------------
        (
            "ARRIVEE AU CENTRE ET RETARD",
            r"\b("
            r"arriver|"
            r"arrivee|"
            r"avance|"
            r"retard\w*|"
            r"combien de temps avant"
            r")\b"
        ),

        # ----------------------------------------------------
        # MODIFICATION ET ANNULATION
        # ----------------------------------------------------
        (
            "MODIFICATION ET ANNULATION",
            r"\b("
            r"annul\w*|"
            r"modifi\w*|"
            r"deplac\w*|"
            r"report\w*"
            r")\b"
        ),

        # ----------------------------------------------------
        # HORAIRES
        # ----------------------------------------------------
        (
            "HORAIRES D'OUVERTURE",
            r"\b("
            r"ouverture|"
            r"fermeture|"
            r"ouvert\w*|"
            r"ferme\w*|"
            r"horaires?|"
            r"samedi|"
            r"dimanche|"
            r"jour\w* ferie\w*"
            r")\b"
        ),

        # ----------------------------------------------------
        # ADRESSE
        # ----------------------------------------------------
        (
            "ADRESSE ET LOCALISATION",
            r"\b("
            r"adresse|"
            r"localisation|"
            r"situe\w*|"
            r"trouve\w*|"
            r"localiser|"
            r"quartier|"
            r"ou est"
            r")\b"
        ),

        # ----------------------------------------------------
        # CONTACT
        # ----------------------------------------------------
        (
            "CONTACT ET SECRETARIAT",
            r"\b("
            r"telephone|"
            r"numero|"
            r"contacter|"
            r"email|"
            r"mail|"
            r"secretariat"
            r")\b"
        ),

        # ----------------------------------------------------
        # PRISE DE RENDEZ-VOUS
        # ----------------------------------------------------
        (
            "PRISE DE RENDEZ-VOUS",
            r"\b("
            r"prendre|"
            r"reserver|"
            r"reservation|"
            r"fixer"
            r")\b.*\b("
            r"rendez[\s-]?vous|"
            r"rdv|"
            r"creneau"
            r")\b"
        ),

        # ----------------------------------------------------
        # PREPARATION AUX EXAMENS
        # ----------------------------------------------------
        (
            "PREPARATION AUX EXAMENS",
            r"\b("
            r"prepar\w*|"
            r"jeun\w*|"
            r"contraste|"
            r"implant\w*|"
            r"metal\w*"
            r")\b"
        ),

        # ----------------------------------------------------
        # RESULTATS
        # ----------------------------------------------------
        (
            "RESULTATS DES EXAMENS",
            r"\b("
            r"resultat\w*|"
            r"interpretation|"
            r"compte rendu|"
            r"rapport medical"
            r")\b"
        ),

        # ----------------------------------------------------
        # EXAMENS PROPOSES
        # ----------------------------------------------------
        (
            "EXAMENS PROPOSES",
            r"\b("
            r"examens? proposes?|"
            r"types? d.examens?|"
            r"quels examens|"
            r"catalogue"
            r")\b"
        ),

        # ----------------------------------------------------
        # CONFIDENTIALITE
        # ----------------------------------------------------
        (
            "CONFIDENTIALITE ET DONNEES PERSONNELLES",
            r"\b("
            r"confidentialite|"
            r"donnees personnelles|"
            r"vie privee"
            r")\b"
        ),

        # ----------------------------------------------------
        # ASSISTANCE HUMAINE
        # ----------------------------------------------------
        (
            "ASSISTANCE HUMAINE ET SITUATIONS URGENTES",
            r"\b("
            r"urgence\w*|"
            r"agent humain|"
            r"parler a quelqu.un"
            r")\b"
        ),
    ]

    for rubrique, motif in regles:
        if re.search(motif, question):
            return rubrique

    return None


# ============================================================
# RECHERCHE SEMANTIQUE + BONUS DE RUBRIQUE
# ============================================================

def rechercher_passages(question, top_k=3):
    """
    Recherche les passages les plus pertinents.

    Étapes :
    1. Encodage de la question.
    2. Similarité cosinus avec les chunks.
    3. Détection de la rubrique pertinente.
    4. Application d'un bonus de classement.
    5. Tri des résultats.

    Le score final sert uniquement au classement.
    Il ne représente pas une probabilité.
    """

    if not question or not str(question).strip():
        return []

    modele, embeddings, metadata = charger_retriever()

    vecteur_question = modele.encode(
        [str(question)],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )[0]

    # Similarité cosinus :
    # les embeddings sont déjà normalisés.
    scores = embeddings @ vecteur_question

    rubrique_attendue = identifier_rubrique_generale(
        question
    )

    candidats = []

    for indice, chunk in enumerate(metadata):

        similarite = float(scores[indice])

        rubrique_chunk = normaliser_question(
            chunk.get("section", "")
        )

        bonus = 0.0

        if rubrique_attendue:
            rubrique_normalisee = normaliser_question(
                rubrique_attendue
            )

            if rubrique_normalisee in rubrique_chunk:
                bonus = SECTION_BONUS

        score_final = similarite + bonus

        candidats.append({
            "chunk_id": chunk["chunk_id"],
            "source": chunk["source"],
            "section": chunk["section"],
            "text": chunk["text"],
            "similarity": round(similarite, 4),
            "section_bonus": round(bonus, 4),
            "ranking_score": round(score_final, 4)
        })

    candidats.sort(
        key=lambda resultat: resultat["ranking_score"],
        reverse=True
    )

    top_k = max(
        1,
        min(int(top_k), len(candidats))
    )

    return candidats[:top_k]


# ============================================================
# TEST DU RETRIEVER
# ============================================================

if __name__ == "__main__":

    questions = [
        "Quels sont vos horaires d'ouverture ?",
        "Quels sont les horaires le samedi ?",
        "Où se trouve le centre MedCall ?",
        "Quel est votre numéro de téléphone ?",
        "Acceptez-vous les paiements par carte bancaire ?",
        "Combien coûte une IRM ?",
        "Quels documents dois-je apporter ?",
        "Combien de temps avant mon rendez-vous dois-je arriver ?",
        "Puis-je prendre un rendez-vous ?",
        "Comment annuler mon rendez-vous ?"
    ]

    print(
        "\n=== MEDCALL-AI : "
        "RETRIEVER GENERAL_INFO ==="
    )

    for question in questions:

        print("\n" + "=" * 65)
        print("QUESTION :", question)

        resultats = rechercher_passages(
            question=question,
            top_k=3
        )

        for rang, resultat in enumerate(
            resultats,
            start=1
        ):
            print(
                f"\nTOP {rang} : "
                f"{resultat['section']}"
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

            print(
                "Chunk ID :",
                resultat["chunk_id"]
            )

        if resultats:
            print(
                "\nPASSAGE LE PLUS PERTINENT :"
            )
            print(resultats[0]["text"])
