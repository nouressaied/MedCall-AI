
from functools import lru_cache
from pathlib import Path

import torch
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification
)

BASE_DIR = Path(__file__).resolve().parents[2]
MODEL_DIR = BASE_DIR / "models" / "xlmr_intents_v3"


@lru_cache(maxsize=1)
def charger_classifieur():
    if not MODEL_DIR.is_dir():
        raise FileNotFoundError(
            f"Modèle introuvable : {MODEL_DIR}"
        )

    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_DIR,
        local_files_only=True
    )

    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_DIR,
        local_files_only=True
    )

    model.eval()
    return tokenizer, model


def classifier_intention(texte):
    if not texte or not texte.strip():
        raise ValueError("Le texte est vide.")

    tokenizer, model = charger_classifieur()

    inputs = tokenizer(
        texte,
        return_tensors="pt",
        truncation=True,
        max_length=64
    )

    with torch.inference_mode():
        logits = model(**inputs).logits
        scores = torch.softmax(logits, dim=-1)[0]

    indice = int(torch.argmax(scores).item())
    intention = model.config.id2label[indice]

    return {
        "intent": intention,
        "score": float(scores[indice].item()),
        "scores": {
            model.config.id2label[i]: round(
                float(scores[i].item()), 4
            )
            for i in range(len(scores))
        }
    }


if __name__ == "__main__":
    texte = (
        "Hello, I'd like to make an appointment "
        "for a right knee MRI."
    )

    resultat = classifier_intention(texte)

    print("\n=== CLASSIFICATION MEDCALL-AI ===")
    print("Phrase :", texte)
    print("Intention :", resultat["intent"])
    print("Score :", f"{resultat['score']:.2%}")
    print("Scores :", resultat["scores"])
