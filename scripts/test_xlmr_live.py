
from pathlib import Path

import torch
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification
)

MODEL_DIR = Path("models/xlmr_intents_v2")

tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)

model = AutoModelForSequenceClassification.from_pretrained(
    MODEL_DIR
)

model.eval()

phrases = [
    "Hello, I'd like to make an appointment for a right knee MRI.",
    "Is there any chance I could get a scan this Thursday?",
    "Do you have anything free tomorrow afternoon?",
    "Where exactly is your imaging center located?",
    "I'm having a CT scan soon. Is there anything I should do beforehand?",
    "Could you please put me down for an ultrasound next Monday?",
    "I only want to know which MRI slots are open this week.",
    "Can someone explain how the MRI examination works?"
]


def classifier(texte):
    inputs = tokenizer(
        texte,
        return_tensors="pt",
        truncation=True,
        max_length=64
    )

    with torch.inference_mode():
        logits = model(**inputs).logits
        probs = torch.softmax(logits, dim=-1)[0]

    predicted_id = int(torch.argmax(probs).item())

    return (
        model.config.id2label[predicted_id],
        float(probs[predicted_id].item())
    )


print("\n=== TEST DE PHRASES INEDITES ===")

for texte in phrases:
    intention, score = classifier(texte)

    print("\nPhrase :", texte)
    print("Intention :", intention)
    print(f"Score du modèle : {score:.2%}")

print("\nTests terminés.")
