
import json
import re
from pathlib import Path


# ==========================================================
# CONFIGURATION
# ==========================================================

BASE_DIR = Path(__file__).resolve().parents[2]

DOCUMENTS_DIR = (
    BASE_DIR / "data" / "documents" / "exam_info"
)

OUTPUT_FILE = (
    BASE_DIR / "data" / "documents" / "exam_chunks.json"
)


# ==========================================================
# 1. CHARGEMENT DES DOCUMENTS
# ==========================================================

def charger_documents():

    documents = []

    for chemin in sorted(DOCUMENTS_DIR.glob("*.txt")):

        texte = chemin.read_text(
            encoding="utf-8-sig"
        ).strip()

        if not texte:
            continue

        documents.append({
            "source": chemin.name,
            "document_id": chemin.stem,
            "text": texte
        })

    return documents


# ==========================================================
# 2. EXTRACTION DES METADONNEES
# ==========================================================

def extraire_metadonnees(document):

    texte = document["text"]

    lignes = texte.splitlines()

    titre = lignes[0].strip() if lignes else ""

    modalite_match = re.search(
        r"(?m)^TYPE D'EXAMEN\s*:\s*(.+)$",
        texte
    )

    region_match = re.search(
        r"(?m)^REGION ANATOMIQUE\s*:\s*(.+)$",
        texte
    )

    return {
        "exam_name": titre,
        "modality": (
            modalite_match.group(1).strip()
            if modalite_match else None
        ),
        "anatomy": (
            region_match.group(1).strip()
            if region_match else None
        )
    }


# ==========================================================
# 3. CHUNKING PAR RUBRIQUE
# ==========================================================

def decouper_document(document):

    texte = document["text"]

    metadata = extraire_metadonnees(document)

    # Séparer les références du contenu informatif
    parties = re.split(
        r"(?m)^SOURCES DOCUMENTAIRES\s*:",
        texte,
        maxsplit=1
    )

    contenu = parties[0].strip()

    references = (
        parties[1].strip()
        if len(parties) > 1 else ""
    )

    # Découper selon les sections numérotées
    sections = re.split(
        r"(?m)^(?=\d+\.\s+[^\n]+$)",
        contenu
    )

    chunks = []

    for section in sections:

        section = section.strip()

        if not section:
            continue

        lignes = section.splitlines()

        premiere_ligne = lignes[0].strip()

        if re.match(r"^\d+\.\s+", premiere_ligne):
            titre_section = premiere_ligne
        else:
            titre_section = "Présentation du document"

        chunk_id = (
            f"{document['document_id']}_"
            f"{len(chunks) + 1:03d}"
        )

        chunks.append({
            "chunk_id": chunk_id,
            "source": document["source"],
            "exam_name": metadata["exam_name"],
            "modality": metadata["modality"],
            "anatomy": metadata["anatomy"],
            "section": titre_section,
            "text": section,
            "char_count": len(section),
            "references": references
        })

    return chunks


# ==========================================================
# 4. PREPARATION DES CHUNKS
# ==========================================================

def preparer_chunks():

    documents = charger_documents()

    if not documents:
        raise FileNotFoundError(
            "Aucun document trouvé dans exam_info."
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


# ==========================================================
# 5. TEST
# ==========================================================

if __name__ == "__main__":

    chunks = preparer_chunks()

    print("\n=== MEDCALL-AI : CHUNKING EXAM_INFO ===")

    print("Nombre de chunks :", len(chunks))

    print("Fichier généré :", OUTPUT_FILE)

    for chunk in chunks:

        print("\n" + "=" * 55)

        print("ID :", chunk["chunk_id"])
        print("Document :", chunk["source"])
        print("Examen :", chunk["exam_name"])
        print("Modalité :", chunk["modality"])
        print("Région :", chunk["anatomy"])
        print("Section :", chunk["section"])
        print("Caractères :", chunk["char_count"])

        print("\nContenu :")
        print(chunk["text"])
