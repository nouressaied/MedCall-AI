
import csv
from pathlib import Path

import torch
from torch.utils.data import Dataset, DataLoader
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from sklearn.metrics import accuracy_score, f1_score

# Configuration
MODEL_NAME = "FacebookAI/xlm-roberta-base"
DATA_DIR = Path("data/intents_v2")
OUTPUT_DIR = Path("models/xlmr_intents_v2")

LABELS = [
    "GENERAL_INFO",
    "EXAM_INFO",
    "CHECK_AVAILABILITY",
    "BOOK_APPOINTMENT",
]

label2id = {label: i for i, label in enumerate(LABELS)}
id2label = {i: label for label, i in label2id.items()}

torch.manual_seed(42)

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

# Paramètres volontairement légers
BATCH_SIZE = 4
EPOCHS = 5
LEARNING_RATE = 2e-5
MAX_LENGTH = 64


class IntentDataset(Dataset):
    def __init__(self, csv_path, tokenizer):
        with open(csv_path, encoding="utf-8") as f:
            self.rows = list(csv.DictReader(f))

        self.tokenizer = tokenizer

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]

        encoded = self.tokenizer(
            row["text"],
            padding="max_length",
            truncation=True,
            max_length=MAX_LENGTH,
            return_tensors="pt",
        )

        return {
            "input_ids": encoded["input_ids"].squeeze(0),
            "attention_mask": encoded["attention_mask"].squeeze(0),
            "labels": torch.tensor(
                label2id[row["intent"]],
                dtype=torch.long
            ),
        }


def evaluer(model, dataloader):
    model.eval()

    predictions = []
    references = []

    with torch.no_grad():
        for batch in dataloader:
            batch = {
                key: value.to(DEVICE)
                for key, value in batch.items()
            }

            outputs = model(**batch)

            predicted = outputs.logits.argmax(dim=-1)

            predictions.extend(predicted.cpu().tolist())
            references.extend(batch["labels"].cpu().tolist())

    accuracy = accuracy_score(references, predictions)
    f1 = f1_score(
        references,
        predictions,
        average="macro",
        zero_division=0
    )

    return accuracy, f1


def main():
    print("\n=== ENTRAINEMENT XLM-ROBERTA ===")
    print("Modèle :", MODEL_NAME)
    print("Appareil :", DEVICE)

    print("\nChargement du tokenizer...")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    print("Chargement du modèle...")
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME,
        num_labels=len(LABELS),
        label2id=label2id,
        id2label=id2label
    )

    model.to(DEVICE)

    train_dataset = IntentDataset(
        DATA_DIR / "train.csv",
        tokenizer
    )

    validation_dataset = IntentDataset(
        DATA_DIR / "validation.csv",
        tokenizer
    )

    train_loader = DataLoader(
        train_dataset,
        batch_size=BATCH_SIZE,
        shuffle=True,
        num_workers=0
    )

    validation_loader = DataLoader(
        validation_dataset,
        batch_size=BATCH_SIZE,
        num_workers=0
    )

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=LEARNING_RATE
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    best_f1 = -1.0

    for epoch in range(EPOCHS):
        model.train()
        total_loss = 0.0

        for batch in train_loader:
            batch = {
                key: value.to(DEVICE)
                for key, value in batch.items()
            }

            optimizer.zero_grad()

            outputs = model(**batch)
            loss = outputs.loss

            loss.backward()

            optimizer.step()

            total_loss += loss.item()

        avg_loss = total_loss / len(train_loader)

        accuracy, f1 = evaluer(
            model,
            validation_loader
        )

        print(f"\n=== EPOCH {epoch + 1}/{EPOCHS} ===")
        print(f"Train loss : {avg_loss:.4f}")
        print(f"Validation accuracy : {accuracy:.4f}")
        print(f"Validation F1 macro : {f1:.4f}")

        if f1 > best_f1:
            best_f1 = f1

            model.save_pretrained(OUTPUT_DIR)
            tokenizer.save_pretrained(OUTPUT_DIR)

            print("Meilleur modèle sauvegardé.")

    print("\n=== ENTRAINEMENT TERMINE ===")
    print("Modèle enregistré dans :", OUTPUT_DIR)
    print(f"Meilleur F1 validation : {best_f1:.4f}")


if __name__ == "__main__":
    main()
