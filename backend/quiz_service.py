import json
import re

from sqlalchemy.orm import Session

from gemini_service import generate_text
from rag_engine import retrieve_relevant_chunks
from models import Quiz


def generate_quiz(user_id, topic, num_questions, db: Session):

    # Step 1: Retrieve study material

    query = topic if topic else "All study topics"

    retrieved_chunks = retrieve_relevant_chunks(
        query=query,
        user_id=user_id,
        top_k=5,
        doc_type="notes"
    )

    if not retrieved_chunks:
        return {
            "message": "No study material found. Please upload study material first.",
            "questions": []
        }

    # Step 2: Prepare source material with indexes

    source_material = []

    for index, chunk in enumerate(retrieved_chunks):

        source_material.append({
            "source_index": index,
            "content": chunk.get("content", ""),
            "source": chunk.get("source", chunk.get("filename", "Unknown")),
            "page": chunk.get("page", chunk.get("page_number"))
        })

    # Step 3: Prepare Gemini prompt

    prompt = f"""
Generate exactly {num_questions} multiple-choice questions.

Topic: {topic if topic else "All topics"}

Use ONLY the following study material:

{json.dumps(source_material)}

Instructions:

1. Generate meaningful questions from the provided material.
2. Each question must have four options A, B, C and D.
3. Provide the correct answer.
4. Explain why the answer is correct.
5. Identify the actual topic.
6. Include the source_index of the material supporting the question.
7. Do not use outside knowledge.
8. Do not invent sources or page numbers.

Return only valid JSON in this format:

{{
    "questions": [
        {{
            "question": "Question",
            "options": {{
                "A": "Option A",
                "B": "Option B",
                "C": "Option C",
                "D": "Option D"
            }},
            "correct_answer": "A",
            "explanation": "Explanation",
            "difficulty": "Easy",
            "topic": "Python",
            "source_index": 0
        }}
    ]
}}

Do not include Markdown code blocks.
"""

    # Step 4: Generate questions

    try:
        response = generate_text(
            prompt,
            temperature=0.3,
            max_tokens=3000
        )
    except Exception:
        response = None

    try:
        if not response:
            raise ValueError("Use context fallback")

        cleaned_response = response.strip()
        if cleaned_response.startswith("```"):
            cleaned_response = cleaned_response.strip("`").strip()
            if cleaned_response.lower().startswith("json"):
                cleaned_response = cleaned_response[4:].strip()

        quiz_data = json.loads(cleaned_response)

        questions = quiz_data["questions"]

        if len(questions) != num_questions:
            raise ValueError("Incorrect number of questions")

        required_fields = [
            "question",
            "options",
            "correct_answer",
            "explanation",
            "difficulty",
            "topic",
            "source_index"
        ]

        for question in questions:

            if not all(key in question for key in required_fields):
                raise ValueError("Missing question fields")

            if question["correct_answer"] not in ["A", "B", "C", "D"]:
                raise ValueError("Invalid correct answer")

            if set(question["options"].keys()) != {"A", "B", "C", "D"}:
                raise ValueError("Invalid options")

            source_index = question["source_index"]

            if not isinstance(source_index, int):
                raise ValueError("Invalid source index")

            if source_index < 0 or source_index >= len(source_material):
                raise ValueError("Source index out of range")

            # Attach verified source metadata from retrieved chunks

            source = source_material[source_index]

            question["source"] = source["source"]
            question["page"] = source["page"]

    except (json.JSONDecodeError, KeyError, ValueError, TypeError):
        questions = []
        available_chunks = [
            source for source in source_material
            if source["content"].strip()
        ]
        for index in range(num_questions):
            source = available_chunks[index % len(available_chunks)]
            sentences = [
                re.sub(r"\s+", " ", sentence).strip()
                for sentence in re.split(r"(?<=[.!?])\s+", source["content"])
                if len(re.sub(r"\s+", " ", sentence).strip()) >= 20
            ]
            if not sentences:
                sentences = [re.sub(r"\s+", " ", source["content"]).strip()]

            correct_text = sentences[index % len(sentences)]
            distractors = [
                "This statement is not provided in the uploaded material.",
                "The uploaded material does not support this statement.",
                "The source does not make this claim."
            ]
            option_texts = [correct_text] + distractors
            option_texts = option_texts[:4]

            questions.append({
                "question": "Which statement is supported by the uploaded material?",
                "options": {
                    "A": option_texts[0],
                    "B": option_texts[1],
                    "C": option_texts[2],
                    "D": option_texts[3]
                },
                "correct_answer": "A",
                "explanation": (
                    f"The statement is taken directly from {source['source']} "
                    f"on page {source['page']}."
                ),
                "difficulty": "Easy",
                "topic": topic if topic else "General",
                "source_index": source["source_index"],
                "source": source["source"],
                "page": source["page"]
            })

    # Step 5: Save quiz in database

    new_quiz = Quiz(
        user_id=user_id,
        questions=questions
    )

    db.add(new_quiz)
    db.commit()
    db.refresh(new_quiz)

    # Step 6: Hide correct answers from students

    student_questions = []

    for question in questions:

        student_questions.append({
            "question": question["question"],
            "options": question["options"],
            "difficulty": question["difficulty"],
            "topic": question["topic"],
            "source": question["source"],
            "page": question["page"]
        })

    return {
        "quiz_id": new_quiz.id,
        "total_questions": len(student_questions),
        "questions": student_questions
    }