
"""Fine-tuning XLM-RoBERTa V3 pour MedCall-AI.

- Utilise data/intents_v3/train.csv et validation.csv
- Sauvegarde dans models/xlmr_intents_v3
- Préserve intégralement XLM-RoBERTa V2
- Sélectionne le meilleur checkpoint selon le F1 macro
- Arrêt anticipé si la validation ne progresse plus
"""

import csv
import random
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
)
from sklearn.metrics import accuracy_score, f1_score


# ============================================================
# CONFIGURATION
# ============================================================

MODEL_NAME = "FacebookAI/xlm-roberta-base"

DATA_DIR = Path("data/intents_v3")
OUTPUT_DIR = Path("models/xlmr_intents_v3")

LABELS = [
    "GENERAL_INFO",
    "EXAM_INFO",
    "CHECK_AVAILABILITY",
    "BOOK_APPOINTMENT",
]

label2id = {
    label: i for i, label in enumerate(LABELS)
}

id2label = {
    i: label for i, label in enumerate(LABELS)
}

SEED = 42
BATCH_SIZE = 4
MAX_EPOCHS = 8
PATIENCE = 2
LEARNING_RATE = 2e-5
MAX_LENGTH = 64

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)


# ============================================================
# REPRODUCTIBILITE
# ============================================================

def fixer_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


# ============================================================
# DATASET
# ============================================================

class IntentDataset(Dataset):

    def __init__(self, csv_path, tokenizer):
        if not csv_path.is_file():
            raise FileNotFoundError(csv_path)

        with csv_path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as f:
            self.rows = list(csv.DictReader(f))

        if not self.rows:
            raise ValueError(
                f"Dataset vide : {csv_path}"
            )

        for row in self.rows:
            if row.get("intent") not in label2id:
                raise ValueError(
                    f"Label inconnu : {row.get('intent')}"
                )

            if not row.get("text", "").strip():
                raise ValueError(
                    f"Phrase vide dans {csv_path}"
                )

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
                dtype=torch.long,
            ),
        }


# ============================================================
# VALIDATION
# ============================================================

def evaluer(model, dataloader):
    model.eval()

    predictions = []
    references = []

    total_loss = 0.0

    with torch.inference_mode():
        for batch in dataloader:
            batch = {
                key: value.to(DEVICE)
                for key, value in batch.items()
            }

            outputs = model(**batch)

            total_loss += outputs.loss.item()

            predicted = outputs.logits.argmax(dim=-1)

            predictions.extend(
                predicted.cpu().tolist()
            )

            references.extend(
                batch["labels"].cpu().tolist()
            )

    accuracy = accuracy_score(
        references,
        predictions
    )

    f1_macro = f1_score(
        references,
        predictions,
        labels=list(range(len(LABELS))),
        average="macro",
        zero_division=0
    )

    validation_loss = total_loss / len(dataloader)

    return {
        "accuracy": accuracy,
        "f1_macro": f1_macro,
        "loss": validation_loss,
    }


# ============================================================
# ENTRAINEMENT
# ============================================================

def main():

    fixer_seed(SEED)

    print("\n=== MEDCALL-AI : XLM-ROBERTA V3 ===")
    print("Modèle :", MODEL_NAME)
    print("Appareil :", DEVICE)
    print("Train :", DATA_DIR / "train.csv")
    print("Validation :", DATA_DIR / "validation.csv")
    print("Sortie :", OUTPUT_DIR)

    print("\nChargement du tokenizer...")

    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_NAME
    )

    print("Chargement du modèle...")

    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME,
        num_labels=len(LABELS),
        label2id=label2id,
        id2label=id2label,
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

    print("\n=== DONNEES ===")
    print("Entraînement :", len(train_dataset))
    print("Validation :", len(validation_dataset))

    train_loader = DataLoader(
        train_dataset,
        batch_size=BATCH_SIZE,
        shuffle=True,
        num_workers=0,
    )

    validation_loader = DataLoader(
        validation_dataset,
        batch_size=BATCH_SIZE,
        shuffle=False,
        num_workers=0,
    )

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=LEARNING_RATE
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    best_f1 = -1.0
    best_epoch = 0
    epochs_without_improvement = 0

    historique = []

    for epoch in range(1, MAX_EPOCHS + 1):

        model.train()

        total_train_loss = 0.0

        for batch in train_loader:

            batch = {
                key: value.to(DEVICE)
                for key, value in batch.items()
            }

            optimizer.zero_grad()

            outputs = model(**batch)

            loss = outputs.loss

            loss.backward()

            # Limite les gradients excessifs.
            torch.nn.utils.clip_grad_norm_(
                model.parameters(),
                max_norm=1.0
            )

            optimizer.step()

            total_train_loss += loss.item()

        train_loss = (
            total_train_loss / len(train_loader)
        )

        metrics = evaluer(
            model,
            validation_loader
        )

        print(
            f"\n=== EPOCH {epoch}/{MAX_EPOCHS} ==="
        )

        print(
            f"Train loss : {train_loss:.4f}"
        )

        print(
            f"Validation loss : {metrics['loss']:.4f}"
        )

        print(
            f"Validation accuracy : "
            f"{metrics['accuracy'] * 100:.2f}%"
        )

        print(
            f"Validation F1 macro : "
            f"{metrics['f1_macro'] * 100:.2f}%"
        )

        historique.append({
            "epoch": epoch,
            "train_loss": round(train_loss, 6),
            "validation_loss": round(metrics["loss"], 6),
            "validation_accuracy": round(
                metrics["accuracy"], 6
            ),
            "validation_f1_macro": round(
                metrics["f1_macro"], 6
            ),
        })

        if metrics["f1_macro"] > best_f1 + 1e-6:

            best_f1 = metrics["f1_macro"]
            best_epoch = epoch

            epochs_without_improvement = 0

            model.save_pretrained(
                OUTPUT_DIR,
                safe_serialization=True
            )

            tokenizer.save_pretrained(
                OUTPUT_DIR
            )

            print(
                "Nouveau meilleur modèle V3 sauvegardé."
            )

        else:
            epochs_without_improvement += 1

            print(
                "Pas d'amélioration du F1 :",
                epochs_without_improvement,
                "/",
                PATIENCE
            )

        if epochs_without_improvement >= PATIENCE:
            print(
                "\nEarly stopping déclenché."
            )
            break

    # Historique des époques.
    history_path = (
        OUTPUT_DIR / "training_history.csv"
    )

    with history_path.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=[
                "epoch",
                "train_loss",
                "validation_loss",
                "validation_accuracy",
                "validation_f1_macro",
            ]
        )

        writer.writeheader()
        writer.writerows(historique)

    print("\n=== ENTRAINEMENT V3 TERMINE ===")
    print("Meilleure époque :", best_epoch)
    print(
        f"Meilleur F1 validation : "
        f"{best_f1 * 100:.2f}%"
    )
    print("Modèle :", OUTPUT_DIR)
    print("Historique :", history_path)
    print("V2 non modifiée.")


if __name__ == "__main__":
    main()
