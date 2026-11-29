import fitz
from pathlib import Path


def extract_text(file_path):

    path = Path(file_path)

    pages = []

    if path.suffix.lower() == ".pdf":

        doc = fitz.open(file_path)

        for page_number, page in enumerate(doc, start=1):

            text = page.get_text("text").strip()

            if text:
                pages.append({
                    "text": text,
                    "page": page_number
                })

        doc.close()

    elif path.suffix.lower() == ".txt":

        text = path.read_text(
            encoding="utf-8",
            errors="replace"
        )

        if text.strip():
            pages.append({
                "text": text,
                "page": 1
            })

    else:
        raise ValueError("Unsupported file format")

    return pages


def create_chunks(
    pages,
    filename,
    doc_type,
    chunk_size=600,
    overlap=100
):

    chunks = []

    step = chunk_size - overlap

    for page in pages:

        text = page["text"]

        for i in range(0, len(text), step):

            chunk_text = text[i:i + chunk_size].strip()

            if not chunk_text:
                continue

            chunks.append({

                "text": chunk_text,

                "metadata": {

                    "filename": filename,

                    "doc_type": doc_type,

                    "page_number": page["page"]

                }

            })

    return chunks