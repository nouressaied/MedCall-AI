
import json
import re
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]

DOCUMENTS_DIR = (
    BASE_DIR / "data" / "documents" / "general_info"
)

OUTPUT_FILE = (
    BASE_DIR / "data" / "documents" / "general_chunks.json"
)


def charger_documents():
    """
    Charge les fichiers .txt du dossier general_info.
    """

    documents = []

    for chemin in sorted(DOCUMENTS_DIR.glob("*.txt")):

        texte = chemin.read_text(
            encoding="utf-8-sig"
        ).strip()

        if texte:
            documents.append({
                "source": chemin.name,
                "text": texte
            })

    return documents


def decouper_document(document):
    """
    Découpage par sections numérotées.

    Chaque rubrique devient un chunk indépendant.
    """

    texte = document["text"]

    sections = re.split(
        r"(?m)^(?=\d+\.\s+[^\n]+$)",
        texte
    )

    chunks = []

    for section in sections:

        section = section.strip()

        if not section:
            continue

        lignes = section.splitlines()

        premiere_ligne = lignes[0].strip()

        if re.match(r"^\d+\.\s+", premiere_ligne):
            titre = premiere_ligne
        else:
            titre = "Présentation générale"

        chunks.append({
            "chunk_id": f"{Path(document['source']).stem}_{len(chunks) + 1:03d}",
            "source": document["source"],
            "section": titre,
            "text": section,
            "char_count": len(section)
        })

    return chunks


def preparer_chunks():

    documents = charger_documents()

    if not documents:
        raise FileNotFoundError(
            "Aucun document trouvé dans general_info."
        )

    tous_les_chunks = []

    for document in documents:
        chunks = decouper_document(document)
        tous_les_chunks.extend(chunks)

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    OUTPUT_FILE.write_text(
        json.dumps(
            tous_les_chunks,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    return tous_les_chunks


if __name__ == "__main__":

    chunks = preparer_chunks()

    print("\n=== MEDCALL-AI : CHUNKING GENERAL_INFO ===")

    print("Nombre de chunks :", len(chunks))
    print("Fichier généré :", OUTPUT_FILE)

    for chunk in chunks:

        print("\n" + "=" * 50)
        print("ID :", chunk["chunk_id"])
        print("Source :", chunk["source"])
        print("Section :", chunk["section"])
        print("Caractères :", chunk["char_count"])
        print("\nContenu :")
        print(chunk["text"])
