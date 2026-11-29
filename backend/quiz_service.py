import json
import re

from sqlalchemy.orm import Session

from gemini_service import generate_text
from rag_engine import retrieve_relevant_chunks
from models import Quiz


def clean_json_response(response):
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    return cleaned


def normalize_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def difficulty_schedule(num_questions):
    if num_questions <= 0:
        return []
    easy = round(num_questions * 0.40)
    hard = round(num_questions * 0.20)
    medium = num_questions - easy - hard
    if easy < 1 and num_questions >= 1:
        easy = 1
        medium = num_questions - easy - hard
    if hard < 1 and num_questions >= 5:
        hard = 1
        medium = num_questions - easy - hard
    schedule = (
        ["Easy"] * easy
        + ["Medium"] * medium
        + ["Hard"] * hard
    )
    return schedule[:num_questions]


def validate_generated_questions(data, num_questions, source_material):
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        return None

    questions = data["questions"]
    if len(questions) != num_questions:
        return None

    required_fields = {
        "question",
        "options",
        "correct_answer",
        "explanation",
        "difficulty",
        "topic",
        "source_index"
    }
    seen_questions = set()
    seen_option_sets = set()
    validated = []

    for question in questions:
        if not isinstance(question, dict) or not required_fields.issubset(question):
            return None

        question_text = re.sub(r"\s+", " ", str(question["question"]).strip())
        normalized_question = normalize_text(question_text)
        if len(question_text) < 20 or normalized_question in seen_questions:
            return None
        if normalize_text(question_text).startswith("which statement is supported"):
            return None
        seen_questions.add(normalized_question)

        options = question["options"]
        if not isinstance(options, dict) or set(options) != {"A", "B", "C", "D"}:
            return None

        normalized_options = []
        for label in ("A", "B", "C", "D"):
            option_text = re.sub(r"\s+", " ", str(options[label]).strip())
            if len(option_text) < 8:
                return None
            normalized_options.append(normalize_text(option_text))

        if len(set(normalized_options)) != 4:
            return None
        option_set = tuple(sorted(normalized_options))
        if option_set in seen_option_sets:
            return None
        seen_option_sets.add(option_set)

        correct_answer = str(question["correct_answer"]).strip().upper()
        if correct_answer not in {"A", "B", "C", "D"}:
            return None
        if normalize_text(options[correct_answer]) not in normalized_options:
            return None

        source_index = question["source_index"]
        if not isinstance(source_index, int):
            return None
        if source_index < 0 or source_index >= len(source_material):
            return None

        difficulty = str(question["difficulty"]).strip().title()
        if difficulty not in {"Easy", "Medium", "Hard"}:
            return None

        topic_name = re.sub(r"\s+", " ", str(question["topic"]).strip())
        explanation = re.sub(r"\s+", " ", str(question["explanation"]).strip())
        if len(topic_name) < 2 or len(explanation) < 10:
            return None

        source = source_material[source_index]
        if not source["source"] or not source["page"]:
            return None
        correct_text = normalize_text(options[correct_answer])
        source_text = normalize_text(source["content"])
        if correct_text not in source_text:
            correct_tokens = set(re.findall(r"[a-z0-9]+", correct_text))
            source_tokens = set(re.findall(r"[a-z0-9]+", source_text))
            overlap = len(correct_tokens & source_tokens) / max(len(correct_tokens), 1)
            if overlap < 0.45:
                return None

        validated.append({
            "question": question_text,
            "options": {
                label: re.sub(r"\s+", " ", str(options[label]).strip())
                for label in ("A", "B", "C", "D")
            },
            "correct_answer": correct_answer,
            "explanation": explanation,
            "difficulty": difficulty,
            "topic": topic_name,
            "source_index": source_index,
            "source": source["source"],
            "page": source["page"]
        })

    actual_difficulties = [item["difficulty"] for item in validated]
    target_difficulties = difficulty_schedule(num_questions)
    if sorted(actual_difficulties) != sorted(target_difficulties):
        return None

    return validated


def create_grounded_fallback_questions(source_material, topic, num_questions):
    unique_sentences = []
    seen_sentences = set()

    for source in source_material:
        content = re.sub(r"\s+", " ", source["content"]).strip()
        candidates = re.split(r"(?<=[.!?])\s+", content)
        if len(candidates) == 1:
            candidates = [content]

        for candidate in candidates:
            candidate = re.sub(r"\s+", " ", candidate).strip()
            normalized = normalize_text(candidate)
            if 25 <= len(candidate) <= 280 and normalized not in seen_sentences:
                seen_sentences.add(normalized)
                unique_sentences.append({
                    "text": candidate,
                    "source": source
                })

    if len(unique_sentences) < 4:
        return None

    question_templates = [
        "According to the uploaded material, which statement accurately describes {topic}? ",
        "Which statement provides the clearest explanation of {topic} in the study material? ",
        "A student is reviewing {topic}. Which statement is consistent with the uploaded material? ",
        "Which of the following statements best applies the material's explanation of {topic}? ",
        "Based on the source, which statement correctly distinguishes or explains {topic}? "
    ]
    if num_questions > len(unique_sentences) or num_questions > len(question_templates):
        return None
    schedule = difficulty_schedule(num_questions)
    questions = []

    for index, difficulty in enumerate(schedule):
        correct = unique_sentences[index % len(unique_sentences)]
        distractor_candidates = [
            item for item in unique_sentences
            if normalize_text(item["text"]) != normalize_text(correct["text"])
        ]
        if len(distractor_candidates) < 3:
            return None

        distractors = distractor_candidates[:3]
        if index % 2:
            distractors = distractor_candidates[-3:]

        option_texts = [correct["text"]] + [item["text"] for item in distractors]
        option_labels = list("ABCD")
        correct_position = index % 4
        if correct_position != 0:
            option_texts.insert(correct_position, option_texts.pop(0))

        options = {
            label: option_texts[position]
            for position, label in enumerate(option_labels)
        }
        question_text = (
            question_templates[index % len(question_templates)].format(
                topic=topic if topic and topic.lower() != "general" else "the topic"
            ).strip()
        )

        questions.append({
            "question": question_text,
            "options": options,
            "correct_answer": option_labels[correct_position],
            "explanation": (
                f"This statement is supported by {correct['source']['source']} "
                f"on page {correct['source']['page']}."
            ),
            "difficulty": difficulty,
            "topic": topic if topic else "General",
            "source_index": correct["source"]["source_index"],
            "source": correct["source"]["source"],
            "page": correct["source"]["page"]
        })

    return questions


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

    target_schedule = difficulty_schedule(num_questions)
    prompt = f"""
Create exactly {num_questions} high-quality multiple-choice questions for the selected topic:
"{topic if topic else 'General'}".

Use ONLY the supplied source chunks. Do not add outside facts.
The difficulty distribution must be exactly:
- Easy: {target_schedule.count("Easy")}
- Medium: {target_schedule.count("Medium")}
- Hard: {target_schedule.count("Hard")}

SOURCE CHUNKS:
{json.dumps(source_material)}

Question requirements:
- Produce a varied mix of definition, concept-understanding, comparison, application, and scenario questions.
- Every question must test a real concept that is explicitly supported by one source chunk.
- Every question must be self-contained and at least 20 characters.
- Do not reuse a question or nearly identical wording.
- Do not use the template "Which statement is supported by the uploaded material?"
- Every option must be a complete, meaningful sentence or phrase.
- Exactly four options: A, B, C, and D.
- Exactly one option is correct.
- The three incorrect options must be plausible and relevant, but contradicted or unsupported by the cited source.
- Do not use placeholders, PDF fragments, "not provided", "none of the above", or duplicated options.
- Set "source_index" to the exact index of the chunk supporting the correct answer.
- Set "explanation" to a short explanation based only on that source.
- Set "difficulty" exactly as Easy, Medium, or Hard.
- Set "topic" to the selected topic or the actual concept stated in the source.
- Do not fabricate filenames or page numbers; source_index is verified afterward.

Return only valid JSON. Use this exact shape:
{{
  "questions": [
    {{
      "question": "A complete topic-specific question",
      "options": {{
        "A": "Complete relevant option",
        "B": "Complete relevant option",
        "C": "Complete relevant option",
        "D": "Complete relevant option"
      }},
      "correct_answer": "B",
      "explanation": "Short grounded explanation",
      "difficulty": "Medium",
      "topic": "Selected topic",
      "source_index": 0
    }}
  ]
}}

If the sources do not contain enough distinct concepts to make valid questions,
return {{"questions": []}} instead of inventing or padding questions.
Do not include Markdown fences.
"""

    # Step 4: Generate questions

    questions = None
    generation_errors = []

    for attempt in range(2):
        try:
            response = generate_text(
                prompt,
                temperature=0.2 if attempt == 0 else 0.35,
                max_tokens=3000
            )
            data = json.loads(clean_json_response(response))
            questions = validate_generated_questions(
                data,
                num_questions,
                source_material
            )
            if questions:
                break
            generation_errors.append("The model response failed structure or quality validation.")
        except Exception as error:
            generation_errors.append(str(error))

    if not questions:
        questions = create_grounded_fallback_questions(
            source_material,
            topic,
            num_questions
        )

    if not questions:
        return {
            "message": (
                "Insufficient distinct topic material was found to generate "
                f"{num_questions} complete, validated quiz questions."
            ),
            "questions": []
        }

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