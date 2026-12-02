
import json
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer


# ==========================================================
# CONFIGURATION
# ==========================================================

BASE_DIR = Path(__file__).resolve().parents[2]

CHUNKS_FILE = (
    BASE_DIR / "data" / "documents" / "general_chunks.json"
)

INDEX_DIR = BASE_DIR / "data" / "vector_store" / "general_info"

MODEL_NAME = (
    "sentence-transformers/"
    "paraphrase-multilingual-MiniLM-L12-v2"
)


# ==========================================================
# GENERATION DES EMBEDDINGS
# ==========================================================

def generer_embeddings():

    print("\n=== MEDCALL-AI : EMBEDDINGS GENERAL_INFO ===")

    # 1. Charger les chunks
    with CHUNKS_FILE.open("r", encoding="utf-8") as fichier:
        chunks = json.load(fichier)

    if not chunks:
        raise ValueError("Aucun chunk à vectoriser.")

    print("Nombre de chunks :", len(chunks))

    # 2. Charger le modèle d'embeddings
    print("\nChargement du modèle multilingue...")
    modele = SentenceTransformer(MODEL_NAME)

    # 3. Préparer les textes
    textes = [
        f"{chunk['section']}\n{chunk['text']}"
        for chunk in chunks
    ]

    # 4. Générer les vecteurs
    print("\nGénération des embeddings...")

    embeddings = modele.encode(
        textes,
        batch_size=16,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=True
    ).astype(np.float32)

    # 5. Sauvegarder les vecteurs et les métadonnées
    INDEX_DIR.mkdir(parents=True, exist_ok=True)

    embeddings_file = INDEX_DIR / "embeddings.npy"
    metadata_file = INDEX_DIR / "metadata.json"
    config_file = INDEX_DIR / "config.json"

    np.save(embeddings_file, embeddings)

    metadata_file.write_text(
        json.dumps(
            chunks,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    config_file.write_text(
        json.dumps(
            {
                "model_name": MODEL_NAME,
                "normalized": True,
                "dimension": int(embeddings.shape[1]),
                "num_chunks": len(chunks)
            },
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    # 6. Afficher les résultats
    print("\n=== RESULTATS ===")
    print("Nombre de vecteurs :", embeddings.shape[0])
    print("Dimension des vecteurs :", embeddings.shape[1])
    print("Forme de la matrice :", embeddings.shape)

    print("\nFichiers enregistrés :")
    print(embeddings_file)
    print(metadata_file)
    print(config_file)

    print("\nPremier vecteur (10 premières valeurs) :")
    print(embeddings[0][:10])

    return embeddings, chunks


if __name__ == "__main__":
    generer_embeddings()
