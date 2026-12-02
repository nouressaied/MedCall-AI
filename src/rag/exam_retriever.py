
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
    BASE_DIR / "data" / "vector_store" / "exam_info"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)

SECTION_BONUS = 0.40
SPECIALIZED_BONUS = 0.12


# ============================================================
# NORMALISATION
# ============================================================

def normaliser(texte):
    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    return " ".join(texte.split())


def normaliser_modalite(modalite):
    m = normaliser(modalite)

    correspondances = {
        "irm": "irm",
        "scanner": "scanner",
        "tdm": "scanner",
        "tomodensitometrie": "scanner",
        "radiographie": "radiographie",
        "radio": "radiographie",
        "echographie": "echographie",
        "echo": "echographie",
    }

    return correspondances.get(m, m)


def modalite_question(question):
    q = normaliser(question)

    motifs = [
        ("irm", r"\birm\b"),
        ("scanner", r"\b(scanner|tdm|tomodensitometrie)\b"),
        ("radiographie", r"\b(radiographie|radio)\b"),
        ("echographie", r"\b(echographie|echo)\b"),
    ]

    trouvees = [
        modalite
        for modalite, motif in motifs
        if re.search(motif, q)
    ]

    return trouvees[0] if len(trouvees) == 1 else None


# ============================================================
# IDENTIFICATION DE LA RUBRIQUE
# ============================================================

def identifier_rubrique(question):
    q = normaliser(question)

    regles = [
        (
            "SECURITE ET LIMITES",
            [
                r"\bimplant",
                r"\bmetal",
                r"\bmetallique",
                r"\bcontre.indication",
                r"\brisque",
                r"\bdanger",
                r"\bsecurite",
                r"\bgrossesse",
            ]
        ),
        (
            "RESULTATS",
            [
                r"\bresultat",
                r"\bcompte.rendu",
                r"\binterpretation",
                r"\bqui analyse",
            ]
        ),
        (
            "DUREE",
            [
                r"\bduree",
                r"\bcombien de temps",
                r"\bcombien de minutes",
                r"\b(dure|durer|durent)\b",
            ]
        ),
        (
            "PREPARATION",
            [
                r"\bprepar",
                r"\bavant l.examen",
                r"\ba jeun",
                r"\bjeuner",
                r"\bvetement",
                r"\bbijou",
            ]
        ),
        (
            "DEROULEMENT",
            [
                r"\bderoul",
                r"\bcomment se passe",
                r"\bcomment ca se passe",
                r"\bpendant l.examen",
                r"\bpendant une",
            ]
        ),
        (
            "PRESENTATION",
            [
                r"\brayons? x",
                r"\bc.est quoi",
                r"\bqu.est.ce qu",
                r"\bdefinition",
                r"\bprincipe",
                r"\bfonctionne",
                r"\butilise",
            ]
        ),
    ]

    for rubrique, motifs in regles:
        if any(re.search(motif, q) for motif in motifs):
            return rubrique

    return None


# ============================================================
# CHARGEMENT DU MODELE ET DE L'INDEX
# ============================================================

@lru_cache(maxsize=1)
def charger_retriever():

    chemin_vecteurs = INDEX_DIR / "embeddings.npy"
    chemin_metadata = INDEX_DIR / "metadata.json"
    chemin_config = INDEX_DIR / "config.json"

    for chemin in [
        chemin_vecteurs,
        chemin_metadata,
        chemin_config
    ]:
        if not chemin.is_file():
            raise FileNotFoundError(
                f"Index manquant : {chemin}"
            )

    embeddings = np.load(
        chemin_vecteurs,
        allow_pickle=False
    )

    metadata = json.loads(
        chemin_metadata.read_text(
            encoding="utf-8"
        )
    )

    config = json.loads(
        chemin_config.read_text(
            encoding="utf-8"
        )
    )

    if len(embeddings) != len(metadata):
        raise ValueError(
            "Nombre de vecteurs différent "
            "du nombre de chunks."
        )

    if config["model_name"] != MODEL_NAME:
        raise ValueError(
            "Le modèle d'embeddings ne correspond "
            "pas à celui utilisé pour l'index."
        )

    modele = SentenceTransformer(MODEL_NAME)

    return modele, embeddings, metadata


# ============================================================
# RECHERCHE RAG DES EXAMENS
# ============================================================

def rechercher_passages_examen(
    question,
    top_k=3,
    modalite=None,
    anatomie=None
):
    """
    Recherche documentaire des examens.

    Priorités :
    1. Modalité demandée.
    2. Fiche anatomique spécialisée si elle existe.
    3. Fiche générale de la même modalité.
    4. Rubrique pertinente.

    Aucune disponibilité n'est calculée ici.
    """

    if not str(question or "").strip():
        return []

    modalite_cible = (
        normaliser_modalite(modalite)
        if modalite
        else modalite_question(question)
    )

    # Évite de mélanger des informations de modalités
    # différentes si aucune modalité n'est identifiée.
    if not modalite_cible:
        return []

    # MEDCALL_EXAM_ANATOMY_FILTER_V1
    from src.exams.entity_extractor import extraire_entites

    entites = extraire_entites(question)

    anatomie_cible = normaliser(
        anatomie or entites.get("anatomy") or "GENERAL"
    )

    modele, embeddings, metadata = charger_retriever()

    vecteur = modele.encode(
        [question],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )[0]

    scores = embeddings @ vecteur

    rubrique_attendue = identifier_rubrique(question)

    resultats = []

    for indice, chunk in enumerate(metadata):

        modalite_chunk = normaliser_modalite(
            chunk.get("modality")
        )

        anatomie_chunk = normaliser(
            chunk.get("anatomy")
        )

        # Ne jamais mélanger deux modalités.
        if modalite_chunk != modalite_cible:
            continue

        est_generale = anatomie_chunk == "general"

        # Si la région est précisée, seules les fiches
        # correspondantes ou générales sont autorisées.
        if anatomie_cible:
            if (
                anatomie_chunk != anatomie_cible
                and not est_generale
            ):
                continue

        similarite = float(scores[indice])

        section_bonus = 0.0

        if rubrique_attendue:
            if normaliser(rubrique_attendue) in normaliser(
                chunk.get("section", "")
            ):
                section_bonus = SECTION_BONUS

        # Une fiche propre à la région demandée
        # est privilégiée face à la fiche générale.
        bonus_specialise = 0.0

        if (
            anatomie_cible
            and anatomie_chunk == anatomie_cible
        ):
            bonus_specialise = SPECIALIZED_BONUS

        score_final = (
            similarite
            + section_bonus
            + bonus_specialise
        )

        resultats.append({
            "chunk_id": chunk["chunk_id"],
            "source": chunk["source"],
            "exam_name": chunk["exam_name"],
            "modality": chunk["modality"],
            "anatomy": chunk["anatomy"],
            "section": chunk["section"],
            "text": chunk["text"],
            "similarity": round(similarite, 4),
            "section_bonus": round(
                section_bonus, 4
            ),
            "specialized_bonus": round(
                bonus_specialise, 4
            ),
            "ranking_score": round(
                score_final, 4
            ),
            "references": chunk.get(
                "references", ""
            ),
            "document_scope": (
                "general"
                if est_generale
                else "specialized"
            ),
        })

    resultats.sort(
        key=lambda item: item["ranking_score"],
        reverse=True
    )

    return resultats[:max(1, int(top_k))]


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":

    tests = [
        (
            "Comment se déroule une IRM du genou ?",
            "IRM",
            "GENOU"
        ),
        (
            "Comment se préparer pour une IRM cérébrale ?",
            "IRM",
            "CERVEAU"
        ),
        (
            "Comment se déroule un scanner thoracique ?",
            "SCANNER",
            "THORAX"
        ),
        (
            "Comment se préparer pour une échographie abdominale ?",
            "Échographie",
            "ABDOMEN"
        ),
        (
            "Une radiographie utilise-t-elle des rayons X ?",
            "Radiographie",
            None
        ),
    ]

    print("\n=== MEDCALL-AI : RETRIEVER EXAMENS ===")

    for question, modalite, anatomie in tests:

        print("\n" + "=" * 65)
        print("QUESTION :", question)

        passages = rechercher_passages_examen(
            question=question,
            modalite=modalite,
            anatomie=anatomie,
            top_k=3
        )

        for rang, passage in enumerate(
            passages, start=1
        ):
            print(
                f"TOP {rang} :",
                passage["section"]
            )

            print("Fichier :", passage["source"])
            print("Modalité :", passage["modality"])
            print("Région :", passage["anatomy"])
            print("Portée :", passage["document_scope"])
            print("Score :", passage["ranking_score"])

        if not passages:
            print("Aucun passage pertinent trouvé.")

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
    BASE_DIR / "data" / "vector_store" / "exam_info"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)

SECTION_BONUS = 0.40
SPECIALIZED_BONUS = 0.12


# ============================================================
# NORMALISATION
# ============================================================

def normaliser(texte):
    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    return " ".join(texte.split())


def normaliser_modalite(modalite):
    m = normaliser(modalite)

    correspondances = {
        "irm": "irm",
        "scanner": "scanner",
        "tdm": "scanner",
        "tomodensitometrie": "scanner",
        "radiographie": "radiographie",
        "radio": "radiographie",
        "echographie": "echographie",
        "echo": "echographie",
    }

    return correspondances.get(m, m)


def modalite_question(question):
    q = normaliser(question)

    motifs = [
        ("irm", r"\birm\b"),
        ("scanner", r"\b(scanner|tdm|tomodensitometrie)\b"),
        ("radiographie", r"\b(radiographie|radio)\b"),
        ("echographie", r"\b(echographie|echo)\b"),
    ]

    trouvees = [
        modalite
        for modalite, motif in motifs
        if re.search(motif, q)
    ]

    return trouvees[0] if len(trouvees) == 1 else None


# ============================================================
# IDENTIFICATION DE LA RUBRIQUE
# ============================================================

def identifier_rubrique(question):
    q = normaliser(question)

    regles = [
        (
            "SECURITE ET LIMITES",
            [
                r"\bimplant",
                r"\bmetal",
                r"\bmetallique",
                r"\bcontre.indication",
                r"\brisque",
                r"\bdanger",
                r"\bsecurite",
                r"\bgrossesse",
            ]
        ),
        (
            "RESULTATS",
            [
                r"\bresultat",
                r"\bcompte.rendu",
                r"\binterpretation",
                r"\bqui analyse",
            ]
        ),
        (
            "DUREE",
            [
                r"\bduree",
                r"\bcombien de temps",
                r"\bcombien de minutes",
                r"\b(dure|durer|durent)\b",
            ]
        ),
        (
            "PREPARATION",
            [
                r"\bprepar",
                r"\bavant l.examen",
                r"\ba jeun",
                r"\bjeuner",
                r"\bvetement",
                r"\bbijou",
            ]
        ),
        (
            "DEROULEMENT",
            [
                r"\bderoul",
                r"\bcomment se passe",
                r"\bcomment ca se passe",
                r"\bpendant l.examen",
                r"\bpendant une",
            ]
        ),
        (
            "PRESENTATION",
            [
                r"\brayons? x",
                r"\bc.est quoi",
                r"\bqu.est.ce qu",
                r"\bdefinition",
                r"\bprincipe",
                r"\bfonctionne",
                r"\butilise",
            ]
        ),
    ]

    for rubrique, motifs in regles:
        if any(re.search(motif, q) for motif in motifs):
            return rubrique

    return None


# ============================================================
# CHARGEMENT DU MODELE ET DE L'INDEX
# ============================================================

@lru_cache(maxsize=1)
def charger_retriever():

    chemin_vecteurs = INDEX_DIR / "embeddings.npy"
    chemin_metadata = INDEX_DIR / "metadata.json"
    chemin_config = INDEX_DIR / "config.json"

    for chemin in [
        chemin_vecteurs,
        chemin_metadata,
        chemin_config
    ]:
        if not chemin.is_file():
            raise FileNotFoundError(
                f"Index manquant : {chemin}"
            )

    embeddings = np.load(
        chemin_vecteurs,
        allow_pickle=False
    )

    metadata = json.loads(
        chemin_metadata.read_text(
            encoding="utf-8"
        )
    )

    config = json.loads(
        chemin_config.read_text(
            encoding="utf-8"
        )
    )

    if len(embeddings) != len(metadata):
        raise ValueError(
            "Nombre de vecteurs différent "
            "du nombre de chunks."
        )

    if config["model_name"] != MODEL_NAME:
        raise ValueError(
            "Le modèle d'embeddings ne correspond "
            "pas à celui utilisé pour l'index."
        )

    modele = SentenceTransformer(MODEL_NAME)

    return modele, embeddings, metadata


# ============================================================
# RECHERCHE RAG DES EXAMENS
# ============================================================

def rechercher_passages_examen(
    question,
    top_k=3,
    modalite=None,
    anatomie=None
):
    """
    Recherche documentaire des examens.

    Priorités :
    1. Modalité demandée.
    2. Fiche anatomique spécialisée si elle existe.
    3. Fiche générale de la même modalité.
    4. Rubrique pertinente.

    Aucune disponibilité n'est calculée ici.
    """

    if not str(question or "").strip():
        return []

    modalite_cible = (
        normaliser_modalite(modalite)
        if modalite
        else modalite_question(question)
    )

    # Évite de mélanger des informations de modalités
    # différentes si aucune modalité n'est identifiée.
    if not modalite_cible:
        return []

    # MEDCALL_EXAM_ANATOMY_FILTER_V1
    from src.exams.entity_extractor import extraire_entites

    entites = extraire_entites(question)

    anatomie_cible = normaliser(
        anatomie or entites.get("anatomy") or "GENERAL"
    )

    modele, embeddings, metadata = charger_retriever()

    vecteur = modele.encode(
        [question],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )[0]

    scores = embeddings @ vecteur

    rubrique_attendue = identifier_rubrique(question)

    resultats = []

    for indice, chunk in enumerate(metadata):

        modalite_chunk = normaliser_modalite(
            chunk.get("modality")
        )

        anatomie_chunk = normaliser(
            chunk.get("anatomy")
        )

        # Ne jamais mélanger deux modalités.
        if modalite_chunk != modalite_cible:
            continue

        est_generale = anatomie_chunk == "general"

        # Si la région est précisée, seules les fiches
        # correspondantes ou générales sont autorisées.
        if anatomie_cible:
            if (
                anatomie_chunk != anatomie_cible
                and not est_generale
            ):
                continue

        similarite = float(scores[indice])

        section_bonus = 0.0

        if rubrique_attendue:
            if normaliser(rubrique_attendue) in normaliser(
                chunk.get("section", "")
            ):
                section_bonus = SECTION_BONUS

        # Une fiche propre à la région demandée
        # est privilégiée face à la fiche générale.
        bonus_specialise = 0.0

        if (
            anatomie_cible
            and anatomie_chunk == anatomie_cible
        ):
            bonus_specialise = SPECIALIZED_BONUS

        score_final = (
            similarite
            + section_bonus
            + bonus_specialise
        )

        resultats.append({
            "chunk_id": chunk["chunk_id"],
            "source": chunk["source"],
            "exam_name": chunk["exam_name"],
            "modality": chunk["modality"],
            "anatomy": chunk["anatomy"],
            "section": chunk["section"],
            "text": chunk["text"],
            "similarity": round(similarite, 4),
            "section_bonus": round(
                section_bonus, 4
            ),
            "specialized_bonus": round(
                bonus_specialise, 4
            ),
            "ranking_score": round(
                score_final, 4
            ),
            "references": chunk.get(
                "references", ""
            ),
            "document_scope": (
                "general"
                if est_generale
                else "specialized"
            ),
        })

    resultats.sort(
        key=lambda item: item["ranking_score"],
        reverse=True
    )

    return resultats[:max(1, int(top_k))]


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":

    tests = [
        (
            "Comment se déroule une IRM du genou ?",
            "IRM",
            "GENOU"
        ),
        (
            "Comment se préparer pour une IRM cérébrale ?",
            "IRM",
            "CERVEAU"
        ),
        (
            "Comment se déroule un scanner thoracique ?",
            "SCANNER",
            "THORAX"
        ),
        (
            "Comment se préparer pour une échographie abdominale ?",
            "Échographie",
            "ABDOMEN"
        ),
        (
            "Une radiographie utilise-t-elle des rayons X ?",
            "Radiographie",
            None
        ),
    ]

    print("\n=== MEDCALL-AI : RETRIEVER EXAMENS ===")

    for question, modalite, anatomie in tests:

        print("\n" + "=" * 65)
        print("QUESTION :", question)

        passages = rechercher_passages_examen(
            question=question,
            modalite=modalite,
            anatomie=anatomie,
            top_k=3
        )

        for rang, passage in enumerate(
            passages, start=1
        ):
            print(
                f"TOP {rang} :",
                passage["section"]
            )

            print("Fichier :", passage["source"])
            print("Modalité :", passage["modality"])
            print("Région :", passage["anatomy"])
            print("Portée :", passage["document_scope"])
            print("Score :", passage["ranking_score"])

        if not passages:
            print("Aucun passage pertinent trouvé.")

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
    BASE_DIR / "data" / "vector_store" / "exam_info"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)

SECTION_BONUS = 0.40
SPECIALIZED_BONUS = 0.12


# ============================================================
# NORMALISATION
# ============================================================

def normaliser(texte):
    texte = str(texte or "").lower()

    texte = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texte)
        if unicodedata.category(caractere) != "Mn"
    )

    return " ".join(texte.split())


def normaliser_modalite(modalite):
    m = normaliser(modalite)

    correspondances = {
        "irm": "irm",
        "scanner": "scanner",
        "tdm": "scanner",
        "tomodensitometrie": "scanner",
        "radiographie": "radiographie",
        "radio": "radiographie",
        "echographie": "echographie",
        "echo": "echographie",
    }

    return correspondances.get(m, m)


def modalite_question(question):
    q = normaliser(question)

    motifs = [
        ("irm", r"\birm\b"),
        ("scanner", r"\b(scanner|tdm|tomodensitometrie)\b"),
        ("radiographie", r"\b(radiographie|radio)\b"),
        ("echographie", r"\b(echographie|echo)\b"),
    ]

    trouvees = [
        modalite
        for modalite, motif in motifs
        if re.search(motif, q)
    ]

    return trouvees[0] if len(trouvees) == 1 else None


# ============================================================
# IDENTIFICATION DE LA RUBRIQUE
# ============================================================

def identifier_rubrique(question):
    q = normaliser(question)

    regles = [
        (
            "SECURITE ET LIMITES",
            [
                r"\bimplant",
                r"\bmetal",
                r"\bmetallique",
                r"\bcontre.indication",
                r"\brisque",
                r"\bdanger",
                r"\bsecurite",
                r"\bgrossesse",
            ]
        ),
        (
            "RESULTATS",
            [
                r"\bresultat",
                r"\bcompte.rendu",
                r"\binterpretation",
                r"\bqui analyse",
            ]
        ),
        (
            "DUREE",
            [
                r"\bduree",
                r"\bcombien de temps",
                r"\bcombien de minutes",
                r"\b(dure|durer|durent)\b",
            ]
        ),
        (
            "PREPARATION",
            [
                r"\bprepar",
                r"\bavant l.examen",
                r"\ba jeun",
                r"\bjeuner",
                r"\bvetement",
                r"\bbijou",
            ]
        ),
        (
            "DEROULEMENT",
            [
                r"\bderoul",
                r"\bcomment se passe",
                r"\bcomment ca se passe",
                r"\bpendant l.examen",
                r"\bpendant une",
            ]
        ),
        (
            "PRESENTATION",
            [
                r"\brayons? x",
                r"\bc.est quoi",
                r"\bqu.est.ce qu",
                r"\bdefinition",
                r"\bprincipe",
                r"\bfonctionne",
                r"\butilise",
            ]
        ),
    ]

    for rubrique, motifs in regles:
        if any(re.search(motif, q) for motif in motifs):
            return rubrique

    return None


# ============================================================
# CHARGEMENT DU MODELE ET DE L'INDEX
# ============================================================

@lru_cache(maxsize=1)
def charger_retriever():

    chemin_vecteurs = INDEX_DIR / "embeddings.npy"
    chemin_metadata = INDEX_DIR / "metadata.json"
    chemin_config = INDEX_DIR / "config.json"

    for chemin in [
        chemin_vecteurs,
        chemin_metadata,
        chemin_config
    ]:
        if not chemin.is_file():
            raise FileNotFoundError(
                f"Index manquant : {chemin}"
            )

    embeddings = np.load(
        chemin_vecteurs,
        allow_pickle=False
    )

    metadata = json.loads(
        chemin_metadata.read_text(
            encoding="utf-8"
        )
    )

    config = json.loads(
        chemin_config.read_text(
            encoding="utf-8"
        )
    )

    if len(embeddings) != len(metadata):
        raise ValueError(
            "Nombre de vecteurs différent "
            "du nombre de chunks."
        )

    if config["model_name"] != MODEL_NAME:
        raise ValueError(
            "Le modèle d'embeddings ne correspond "
            "pas à celui utilisé pour l'index."
        )

    modele = SentenceTransformer(MODEL_NAME)

    return modele, embeddings, metadata


# ============================================================
# RECHERCHE RAG DES EXAMENS
# ============================================================

def rechercher_passages_examen(
    question,
    top_k=3,
    modalite=None,
    anatomie=None
):
    """
    Recherche documentaire des examens.

    Priorités :
    1. Modalité demandée.
    2. Fiche anatomique spécialisée si elle existe.
    3. Fiche générale de la même modalité.
    4. Rubrique pertinente.

    Aucune disponibilité n'est calculée ici.
    """

    if not str(question or "").strip():
        return []

    modalite_cible = (
        normaliser_modalite(modalite)
        if modalite
        else modalite_question(question)
    )

    # Évite de mélanger des informations de modalités
    # différentes si aucune modalité n'est identifiée.
    if not modalite_cible:
        return []

    # MEDCALL_EXAM_ANATOMY_FILTER_V1
    from src.exams.entity_extractor import extraire_entites

    entites = extraire_entites(question)

    anatomie_cible = normaliser(
        anatomie or entites.get("anatomy") or "GENERAL"
    )

    modele, embeddings, metadata = charger_retriever()

    vecteur = modele.encode(
        [question],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )[0]

    scores = embeddings @ vecteur

    rubrique_attendue = identifier_rubrique(question)

    resultats = []

    for indice, chunk in enumerate(metadata):

        modalite_chunk = normaliser_modalite(
            chunk.get("modality")
        )

        anatomie_chunk = normaliser(
            chunk.get("anatomy")
        )

        # Ne jamais mélanger deux modalités.
        if modalite_chunk != modalite_cible:
            continue

        est_generale = anatomie_chunk == "general"

        # Si la région est précisée, seules les fiches
        # correspondantes ou générales sont autorisées.
        if anatomie_cible:
            if (
                anatomie_chunk != anatomie_cible
                and not est_generale
            ):
                continue

        similarite = float(scores[indice])

        section_bonus = 0.0

        if rubrique_attendue:
            if normaliser(rubrique_attendue) in normaliser(
                chunk.get("section", "")
            ):
                section_bonus = SECTION_BONUS

        # Une fiche propre à la région demandée
        # est privilégiée face à la fiche générale.
        bonus_specialise = 0.0

        if (
            anatomie_cible
            and anatomie_chunk == anatomie_cible
        ):
            bonus_specialise = SPECIALIZED_BONUS

        score_final = (
            similarite
            + section_bonus
            + bonus_specialise
        )

        resultats.append({
            "chunk_id": chunk["chunk_id"],
            "source": chunk["source"],
            "exam_name": chunk["exam_name"],
            "modality": chunk["modality"],
            "anatomy": chunk["anatomy"],
            "section": chunk["section"],
            "text": chunk["text"],
            "similarity": round(similarite, 4),
            "section_bonus": round(
                section_bonus, 4
            ),
            "specialized_bonus": round(
                bonus_specialise, 4
            ),
            "ranking_score": round(
                score_final, 4
            ),
            "references": chunk.get(
                "references", ""
            ),
            "document_scope": (
                "general"
                if est_generale
                else "specialized"
            ),
        })

    resultats.sort(
        key=lambda item: item["ranking_score"],
        reverse=True
    )

    return resultats[:max(1, int(top_k))]


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":

    tests = [
        (
            "Comment se déroule une IRM du genou ?",
            "IRM",
            "GENOU"
        ),
        (
            "Comment se préparer pour une IRM cérébrale ?",
            "IRM",
            "CERVEAU"
        ),
        (
            "Comment se déroule un scanner thoracique ?",
            "SCANNER",
            "THORAX"
        ),
        (
            "Comment se préparer pour une échographie abdominale ?",
            "Échographie",
            "ABDOMEN"
        ),
        (
            "Une radiographie utilise-t-elle des rayons X ?",
            "Radiographie",
            None
        ),
    ]

    print("\n=== MEDCALL-AI : RETRIEVER EXAMENS ===")

    for question, modalite, anatomie in tests:

        print("\n" + "=" * 65)
        print("QUESTION :", question)

        passages = rechercher_passages_examen(
            question=question,
            modalite=modalite,
            anatomie=anatomie,
            top_k=3
        )

        for rang, passage in enumerate(
            passages, start=1
        ):
            print(
                f"TOP {rang} :",
                passage["section"]
            )

            print("Fichier :", passage["source"])
            print("Modalité :", passage["modality"])
            print("Région :", passage["anatomy"])
            print("Portée :", passage["document_scope"])
            print("Score :", passage["ranking_score"])

        if not passages:
            print("Aucun passage pertinent trouvé.")
