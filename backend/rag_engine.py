from gemini_service import (
    generate_answer,
    GeminiTemporaryUnavailable,
    GeminiRequestError
)
from vector_store import retrieve_chunks


def retrieve_relevant_chunks(query, user_id, top_k=5, doc_type=None):

    results = retrieve_chunks(
        query=query,
        user_id=user_id,
        top_k=top_k,
        doc_type=doc_type
    )

    retrieved_data = []

    if not results["documents"]:
        return retrieved_data

    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    for text, metadata, distance in zip(
        documents,
        metadatas,
        distances
    ):

        retrieved_data.append({
            "content": text,
            "source": metadata.get("filename"),
            "page_number": metadata.get("page_number"),
            "document_type": metadata.get("doc_type"),
            "relevance_distance": distance
        })

    return retrieved_data
def generate_rag_response(question, user_id):

    # Step 1: Retrieve relevant chunks
    retrieved_chunks = retrieve_relevant_chunks(
        query=question,
        user_id=user_id,
        top_k=5
    )

    if not retrieved_chunks:
        return {
            "answer": "I couldn't find relevant information in your uploaded study material.",
            "sources": []
        }

    # Step 2: Generate answer using Gemini
    try:
        answer = generate_answer(
            question,
            retrieved_chunks
        )
    except (GeminiTemporaryUnavailable, GeminiRequestError):
        excerpts = []
        for chunk in retrieved_chunks[:3]:
            excerpts.append(
                f"{chunk['content'].strip()[:500]} "
                f"(Source: {chunk['source']}, page {chunk['page_number']})"
            )
        answer = (
            "The AI model is temporarily unavailable. "
            "The closest relevant text in the uploaded material is:\n\n"
            + "\n\n".join(excerpts)
        )

    # Step 3: Prepare citations from retrieved metadata
    sources = []

    seen = set()

    for chunk in retrieved_chunks:

        source_key = (
            chunk["source"],
            chunk["page_number"]
        )

        if source_key not in seen:

            seen.add(source_key)

            sources.append({
                "filename": chunk["source"],
                "page_number": chunk["page_number"]
            })

    return {
        "answer": answer,
        "sources": sources
    }