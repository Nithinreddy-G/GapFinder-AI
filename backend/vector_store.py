import chromadb
from pathlib import Path

# Project storage directory
BASE_DIR = Path(__file__).resolve().parent.parent
CHROMA_DIR = BASE_DIR / "storage" / "chroma_db"

CHROMA_DIR.mkdir(parents=True, exist_ok=True)

# Persistent ChromaDB client
client = chromadb.PersistentClient(
    path=str(CHROMA_DIR)
)

# Create collection
collection = client.get_or_create_collection(
    name="gapfinder_documents",
    metadata={"hnsw:space": "cosine"}
)


def store_chunks(chunks, user_id, document_id):

    ids = []
    documents = []
    metadatas = []

    for index, chunk in enumerate(chunks):

        ids.append(
            f"user_{user_id}_doc_{document_id}_chunk_{index}"
        )

        documents.append(chunk["text"])

        metadata = chunk["metadata"].copy()

        metadata["user_id"] = user_id
        metadata["document_id"] = document_id

        metadatas.append(metadata)

    if documents:
        collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas
        )

    return len(documents)


def retrieve_chunks(query, user_id, top_k=5, doc_type=None):

    if doc_type:
        where = {
            "$and": [
                {"user_id": user_id},
                {"doc_type": doc_type}
            ]
        }
    else:
        where = {"user_id": user_id}

    results = collection.query(
        query_texts=[query],
        n_results=top_k,
        where=where
    )

    return results