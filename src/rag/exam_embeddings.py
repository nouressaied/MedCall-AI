
import json
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer


# ==========================================================
# CONFIGURATION
# ==========================================================

BASE_DIR = Path(__file__).resolve().parents[2]

CHUNKS_FILE = (
    BASE_DIR / "data" / "documents" / "exam_chunks.json"
)

INDEX_DIR = (
    BASE_DIR / "data" / "vector_store" / "exam_info"
)

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)


# ==========================================================
# GENERATION DES EMBEDDINGS
# ==========================================================

def construire_index():

    if not CHUNKS_FILE.exists():
        raise FileNotFoundError(
            "Exécute d'abord : python -m src.rag.exam_loader"
        )

    chunks = json.loads(
        CHUNKS_FILE.read_text(encoding="utf-8")
    )

    if not chunks:
        raise ValueError(
            "Aucun chunk EXAM_INFO trouvé."
        )

    # Ajouter les métadonnées aux textes à vectoriser
    textes = [
        (
            f"Examen : {chunk['exam_name']}\n"
            f"Modalité : {chunk['modality']}\n"
            f"Région : {chunk['anatomy']}\n"
            f"Rubrique : {chunk['section']}\n"
            f"{chunk['text']}"
        )
        for chunk in chunks
    ]

    print("\n=== MEDCALL-AI : EMBEDDINGS EXAM_INFO ===")

    print("Chargement du modèle Sentence Transformers...")

    modele = SentenceTransformer(MODEL_NAME)

    embeddings = modele.encode(
        textes,
        normalize_embeddings=True,
        convert_to_numpy=True,
        batch_size=16,
        show_progress_bar=True
    ).astype(np.float32)

    # Créer le dossier de l'index vectoriel
    INDEX_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Sauvegarder les vecteurs
    np.save(
        INDEX_DIR / "embeddings.npy",
        embeddings
    )

    # Sauvegarder les métadonnées
    (INDEX_DIR / "metadata.json").write_text(
        json.dumps(
            chunks,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    # Sauvegarder la configuration
    (INDEX_DIR / "config.json").write_text(
        json.dumps(
            {
                "model_name": MODEL_NAME,
                "normalized": True,
                "dimension": int(embeddings.shape[1]),
                "num_chunks": len(chunks)
            },
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nNombre de chunks :", len(chunks))
    print("Nombre de vecteurs :", len(embeddings))
    print("Dimension :", embeddings.shape[1])
    print("Forme de la matrice :", embeddings.shape)
    print("Index enregistré dans :", INDEX_DIR)

    return embeddings


if __name__ == "__main__":
    construire_index()
