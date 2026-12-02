
import sys
from functools import lru_cache
import torch
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

# Modèle de traduction français -> anglais
MODEL_NAME = "Helsinki-NLP/opus-mt-fr-en"


@lru_cache(maxsize=1)
def charger_modele():
    print("Chargement du modèle de traduction...")

    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    model = AutoModelForSeq2SeqLM.from_pretrained(
        MODEL_NAME
    )

    model.eval()

    return tokenizer, model


def traduire_vers_anglais(texte, langue_source="fr"):

    if not texte or not texte.strip():
        raise ValueError("Le texte à traduire est vide.")

    # Si le patient parle anglais, aucune traduction
    if langue_source == "en":
        return texte

    # Version actuelle : français -> anglais
    if langue_source != "fr":
        raise ValueError(
            f"Langue non encore prise en charge : {langue_source}"
        )

    tokenizer, model = charger_modele()

    entrees = tokenizer(
        texte,
        return_tensors="pt",
        truncation=True,
        max_length=256
    )

    with torch.inference_mode():
        sorties = model.generate(
            **entrees,
            max_new_tokens=128,
            num_beams=4
        )

    traduction = tokenizer.decode(
        sorties[0],
        skip_special_tokens=True
    )

    return traduction


if __name__ == "__main__":

    texte = (
        "Bonjour, je voudrais prendre un rendez-vous "
        "pour une IRM du genou droit."
    )

    if len(sys.argv) > 1:
        texte = " ".join(sys.argv[1:])

    print("\n=== TRADUCTION MEDCALL-AI ===")
    print("Texte original :", texte)

    resultat = traduire_vers_anglais(
        texte,
        langue_source="fr"
    )

    print("Langue cible : en")
    print("Traduction :", resultat)
