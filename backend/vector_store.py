import chromadb
import hashlib
import math
import re
from pathlib import Path

# Project storage directory
BASE_DIR = Path(__file__).resolve().parent.parent
CHROMA_DIR = BASE_DIR / "storage" / "chroma_db"

CHROMA_DIR.mkdir(parents=True, exist_ok=True)


class LightweightEmbeddingFunction:
    """Deterministic local embeddings for low-memory deployments."""

    @staticmethod
    def name():
        return "lightweight_hash_embedding"

    @staticmethod
    def build_from_config(config):
        return LightweightEmbeddingFunction()

    def get_config(self):
        return {"dimension": 384}

    def embed_query(self, input):
        return self.__call__(input)

    def embed_documents(self, input):
        return self.__call__(input)

    def __call__(self, input):
        embeddings = []
        for text in input:
            vector = [0.0] * 384
            normalized = re.findall(r"[A-Za-z0-9]+", str(text).lower())
            terms = normalized + [
                f"{normalized[i]}_{normalized[i + 1]}"
                for i in range(len(normalized) - 1)
            ]
            if not terms:
                embeddings.append(vector)
                continue
            for term in terms:
                digest = hashlib.sha256(term.encode("utf-8")).digest()
                index = int.from_bytes(digest[:2], "big") % len(vector)
                sign = 1.0 if digest[2] % 2 == 0 else -1.0
                vector[index] += sign
            magnitude = math.sqrt(sum(value * value for value in vector))
            if magnitude:
                vector = [value / magnitude for value in vector]
            embeddings.append(vector)
        return embeddings

# Persistent ChromaDB client
client = chromadb.PersistentClient(
    path=str(CHROMA_DIR)
)

# Create collection
collection = client.get_or_create_collection(
    name="gapfinder_documents_lightweight_v2",
    metadata={"hnsw:space": "cosine"},
    embedding_function=LightweightEmbeddingFunction()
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