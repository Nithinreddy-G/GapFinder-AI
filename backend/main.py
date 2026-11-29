from datetime import date, timedelta
import os
import json
import re

from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from database import Base, engine, get_db, SessionLocal
from models import User, Document, Quiz, QuizAttempt, Topic, RevisionPlan
from schemas import UserRegister, UserLogin, RevisionPlanRequest
from quiz_schemas import QuizSubmission
from auth import hash_password, verify_password
from documents import router as document_router
from quiz_service import generate_quiz
from rag_engine import generate_rag_response, retrieve_relevant_chunks
from gemini_service import GeminiTemporaryUnavailable, GeminiRequestError
from gemini_service import generate_text
from ingestion import extract_text

Base.metadata.create_all(bind=engine)


def seed_demo_account(db: Session):
    demo = db.query(User).filter(User.email == "student@demo.com").first()
    if demo:
        return
    db.add(User(
        name="Demo Student",
        email="student@demo.com",
        password=hash_password("demo123")
    ))
    db.commit()


startup_db = SessionLocal()
try:
    seed_demo_account(startup_db)
finally:
    startup_db.close()

app = FastAPI(title="GapFinder AI")


@app.exception_handler(GeminiTemporaryUnavailable)
async def gemini_temporary_handler(
    request: Request,
    error: GeminiTemporaryUnavailable
):
    return JSONResponse(
        status_code=503,
        content={"detail": str(error)}
    )


@app.exception_handler(GeminiRequestError)
async def gemini_request_handler(
    request: Request,
    error: GeminiRequestError
):
    return JSONResponse(
        status_code=502,
        content={"detail": str(error)}
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5500",
        *(origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip())
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(document_router)


# ---------------- HOME ----------------

@app.get("/")
def home():
    return {"message": "Welcome to GapFinder AI"}


@app.get("/health")
def health():
    return {"status": "healthy"}


# ---------------- AUTHENTICATION ----------------

@app.post("/auth/register")
def register(user: UserRegister, db: Session = Depends(get_db)):

    existing_user = db.query(User).filter(
        User.email == user.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    new_user = User(
        name=user.name,
        email=user.email,
        password=hash_password(user.password)
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "Registration successful",
        "user_id": new_user.id,
        "name": new_user.name,
        "email": new_user.email
    }


@app.post("/auth/login")
def login(user: UserLogin, db: Session = Depends(get_db)):

    existing_user = db.query(User).filter(
        User.email == user.email
    ).first()

    if not existing_user:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    if not verify_password(
        user.password,
        existing_user.password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    return {
        "message": "Login successful",
        "user_id": existing_user.id,
        "name": existing_user.name,
        "email": existing_user.email
    }


# ---------------- RAG SEARCH ----------------

@app.get("/rag/search")
def rag_search(
    query: str,
    user_id: int,
    db: Session = Depends(get_db)
):

    results = retrieve_relevant_chunks(
        query=query,
        user_id=user_id,
        top_k=5
    )

    return {
        "query": query,
        "results": results
    }


# ---------------- RAG ASK ----------------

@app.post("/rag/ask")
def rag_ask(
    query: str,
    user_id: int,
    db: Session = Depends(get_db)
):
    try:
        result = generate_rag_response(
            question=query,
            user_id=user_id
        )
    except GeminiTemporaryUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))
    except GeminiRequestError as error:
        raise HTTPException(status_code=502, detail=str(error))
    except Exception as error:
        message = str(error).lower()
        if any(code in message for code in ["503", "504", "unavailable", "timeout", "deadline"]):
            raise HTTPException(
                status_code=503,
                detail="Gemini is temporarily unavailable. Please try again later."
            )
        raise HTTPException(status_code=502, detail="Gemini could not complete the request.")
    except RuntimeError as error:
        message = str(error).lower()
        if any(code in message for code in ["503", "504", "unavailable", "timeout", "deadline"]):
            raise HTTPException(
                status_code=503,
                detail="Gemini is temporarily unavailable. Please try again later."
            )
        raise HTTPException(status_code=502, detail="Gemini could not complete the request.")
    except Exception as error:
        message = str(error).lower()
        if any(code in message for code in ["503", "504", "unavailable", "timeout", "deadline"]):
            raise HTTPException(
                status_code=503,
                detail="Gemini is temporarily unavailable. Please try again later."
            )
        raise HTTPException(status_code=502, detail="Gemini could not complete the request.")

    return result


# ---------------- QUIZ GENERATION ----------------

@app.get("/quiz/generate")
def create_quiz(
    user_id: int,
    topic: str = "General",
    num_questions: int = 5,
    db: Session = Depends(get_db)
):

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    if num_questions < 1 or num_questions > 20:
        raise HTTPException(
            status_code=400,
            detail="Number of questions must be between 1 and 20"
        )

    try:
        return generate_quiz(
            user_id=user_id,
            topic=topic,
            num_questions=num_questions,
            db=db
        )
    except GeminiTemporaryUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))
    except GeminiRequestError as error:
        raise HTTPException(status_code=502, detail=str(error))


# ---------------- QUIZ SUBMISSION ----------------

@app.post("/quiz/submit")
def submit_quiz(
    submission: QuizSubmission,
    db: Session = Depends(get_db)
):

    quiz = db.query(Quiz).filter(
        Quiz.id == submission.quiz_id
    ).first()

    if not quiz:
        raise HTTPException(
            status_code=404,
            detail="Quiz not found"
        )

    if submission.user_id is not None and quiz.user_id != submission.user_id:
        raise HTTPException(
            status_code=403,
            detail="You are not allowed to submit this quiz"
        )

    questions = quiz.questions

    if not questions:
        raise HTTPException(
            status_code=400,
            detail="This quiz has no questions"
        )

    correct_count = 0
    wrong_count = 0

    review = []
    topic_results = {}

    for index, question in enumerate(questions):

        selected_answer = submission.answers.get(str(index))
        correct_answer = question.get("correct_answer")

        is_correct = (
            selected_answer == correct_answer
            and selected_answer is not None
        )

        if is_correct:
            correct_count += 1
        else:
            wrong_count += 1

        topic_name = question.get("topic", "General")

        if topic_name not in topic_results:
            topic_results[topic_name] = {
                "correct": 0,
                "total": 0
            }

        topic_results[topic_name]["total"] += 1

        if is_correct:
            topic_results[topic_name]["correct"] += 1

        review.append({
            "question": question.get("question"),
            "selected_answer": selected_answer,
            "correct_answer": correct_answer,
            "is_correct": is_correct,
            "explanation": question.get("explanation", ""),
            "source": question.get("source", "Uploaded material"),
            "page": question.get("page")
        })

    total_questions = len(questions)

    percentage = round(
        (correct_count / total_questions) * 100,
        2
    )

    topic_performance = {}

    for topic, result in topic_results.items():

        accuracy = round(
            (result["correct"] / result["total"]) * 100,
            2
        )

        if accuracy < 50:
            status = "Weak"
        elif accuracy < 80:
            status = "Medium"
        else:
            status = "Strong"

        topic_performance[topic] = {
            "correct": result["correct"],
            "total": result["total"],
            "accuracy": accuracy,
            "status": status
        }

    attempt = QuizAttempt(
        user_id=quiz.user_id,
        quiz_id=quiz.id,
        answers=submission.answers,
        score=correct_count,
        total_questions=total_questions,
        topic_performance=topic_performance
    )

    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    return {
        "message": "Quiz submitted successfully",
        "attempt_id": attempt.id,
        "score": correct_count,
        "total_questions": total_questions,
        "wrong_answers": wrong_count,
        "percentage": percentage,
        "topic_performance": topic_performance,
        "review": review
    }


# ---------------- QUIZ HISTORY ----------------

@app.get("/quiz/history/{user_id}")
def quiz_history(
    user_id: int,
    db: Session = Depends(get_db)
):

    attempts = db.query(QuizAttempt).filter(
        QuizAttempt.user_id == user_id
    ).order_by(
        QuizAttempt.attempted_at.desc()
    ).all()

    return {
        "user_id": user_id,
        "total_attempts": len(attempts),
        "attempts": [
            {
                "attempt_id": attempt.id,
                "quiz_id": attempt.quiz_id,
                "score": attempt.score,
                "total_questions": attempt.total_questions,
                "percentage": round(
                    (attempt.score / attempt.total_questions) * 100,
                    2
                ) if attempt.total_questions else 0,
                "topic_performance": attempt.topic_performance,
                "attempted_at": attempt.attempted_at
            }
            for attempt in attempts
        ]
    }


# ---------------- DIAGNOSTIC GAP REPORT ----------------

@app.get("/diagnostic/gap-report")
def get_gap_report(
    user_id: int,
    db: Session = Depends(get_db)
):

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    attempts = db.query(QuizAttempt).filter(
        QuizAttempt.user_id == user_id
    ).all()

    topic_summary = {}

    # Combine performance across all quiz attempts
    for attempt in attempts:

        performance = attempt.topic_performance or {}

        for topic, data in performance.items():

            if topic not in topic_summary:
                topic_summary[topic] = {
                    "correct": 0,
                    "total": 0
                }

            topic_summary[topic]["correct"] += data.get("correct", 0)
            topic_summary[topic]["total"] += data.get("total", 0)

    syllabus_topics = db.query(Topic).filter(
        Topic.user_id == user_id
    ).all()

    all_topics = []

    # Analyze attempted topics
    for topic, data in topic_summary.items():

        total = data["total"]
        correct = data["correct"]

        accuracy = round(
            (correct / total) * 100,
            2
        ) if total > 0 else 0

        if accuracy < 50:
            status = "Weak"
            reason = "Your accuracy is below 50%."
        elif accuracy < 80:
            status = "Medium"
            reason = "You need more practice in this topic."
        else:
            status = "Strong"
            reason = "You have demonstrated good understanding."

        syllabus_topic = next(
            (
                item for item in syllabus_topics
                if item.name.lower() == topic.lower()
            ),
            None
        )

        weightage = (
            syllabus_topic.exam_weightage
            if syllabus_topic else 1.0
        ) or 1.0

        frequency = (
            syllabus_topic.past_paper_frequency
            if syllabus_topic else 0
        ) or 0

        priority_score = (
            (1 - accuracy / 100)
            * weightage
            * (1 + frequency * 0.2)
        )

        all_topics.append({
            "topic": topic,
            "correct": correct,
            "total": total,
            "accuracy": accuracy,
            "status": status,
            "exam_weightage": weightage,
            "past_paper_frequency": frequency,
            "priority_score": round(priority_score, 2),
            "reason": reason
        })

    # Add syllabus topics that have not been attempted
    for syllabus_topic in syllabus_topics:

        already_exists = any(
            item["topic"].lower() == syllabus_topic.name.lower()
            for item in all_topics
        )

        if not already_exists:

            weightage = syllabus_topic.exam_weightage or 1.0
            frequency = syllabus_topic.past_paper_frequency or 0

            priority_score = (
                weightage * (1 + frequency * 0.2)
            )

            all_topics.append({
                "topic": syllabus_topic.name,
                "correct": 0,
                "total": 0,
                "accuracy": None,
                "status": "Not Attempted",
                "exam_weightage": weightage,
                "past_paper_frequency": frequency,
                "priority_score": round(priority_score, 2),
                "reason": "This topic has not been attempted yet."
            })

    # Sort by study priority
    all_topics.sort(
        key=lambda item: item["priority_score"],
        reverse=True
    )

    weak_topics = [
        item for item in all_topics
        if item["status"] == "Weak"
    ]

    medium_topics = [
        item for item in all_topics
        if item["status"] == "Medium"
    ]

    strong_topics = [
        item for item in all_topics
        if item["status"] == "Strong"
    ]

    not_attempted_topics = [
        item for item in all_topics
        if item["status"] == "Not Attempted"
    ]

    return {
        "user_id": user_id,
        "total_topics": len(all_topics),
        "weak_count": len(weak_topics),
        "medium_count": len(medium_topics),
        "strong_count": len(strong_topics),
        "not_attempted_count": len(not_attempted_topics),
        "weak_topics": weak_topics,
        "medium_topics": medium_topics,
        "strong_topics": strong_topics,
        "not_attempted_topics": not_attempted_topics,
        "all_topics": all_topics
    }


@app.get("/topics/{user_id}")
def get_topics(user_id: int, db: Session = Depends(get_db)):
    topics = db.query(Topic).filter(Topic.user_id == user_id).all()
    return {
        "user_id": user_id,
        "topics": [
            {
                "id": topic.id,
                "name": topic.name,
                "parent_topic": topic.parent_topic,
                "exam_weightage": topic.exam_weightage,
                "past_paper_frequency": topic.past_paper_frequency
            }
            for topic in topics
        ]
    }


@app.post("/topics/extract/{user_id}")
def extract_topics(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    documents = db.query(Document).filter(
        Document.user_id == user_id,
        Document.doc_type == "syllabus"
    ).all()
    if not documents:
        return {"message": "Upload a syllabus document first.", "topics": []}

    material = []
    for document in documents:
        pages = extract_text(document.file_path)
        for page in pages[:40]:
            material.append(
                f"Filename: {document.filename}\nPage: {page['page']}\n"
                f"{page['text'][:3000]}"
            )

    context = "\n\n".join(material)[:30000]
    prompt = f"""
Extract only the syllabus topics and subtopics explicitly present in this material.
Do not infer or add outside topics.
Return valid JSON only:
{{"topics":[{{"name":"Parent topic","subtopics":["Subtopic"]}}]}}

SYLLABUS MATERIAL:
{context}
"""
    try:
        response = generate_text(prompt, temperature=0.1, max_tokens=2000)
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        data = json.loads(cleaned)
    except GeminiTemporaryUnavailable as error:
        fallback_topics = []
        seen_names = set()
        for block in material:
            text = block.split("\n", 2)[-1] if "\n" in block else block
            for line in text.splitlines():
                cleaned_line = re.sub(r"\s+", " ", line).strip(" -*#:\t")
                if (
                    3 <= len(cleaned_line) <= 80
                    and not cleaned_line.endswith((".", "?", "!"))
                    and cleaned_line.lower() not in seen_names
                ):
                    seen_names.add(cleaned_line.lower())
                    fallback_topics.append({
                        "name": cleaned_line,
                        "subtopics": []
                    })
                if len(fallback_topics) >= 12:
                    break
            if len(fallback_topics) >= 12:
                break
        data = {"topics": fallback_topics}
    except GeminiRequestError as error:
        raise HTTPException(status_code=502, detail=str(error))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=502,
            detail="Topic extraction returned invalid structured data."
        )

    for hierarchy in data.get("topics", []):
        parent = str(hierarchy.get("name", "")).strip()
        if not parent:
            continue
        existing = db.query(Topic).filter(
            Topic.user_id == user_id,
            Topic.name == parent,
            Topic.parent_topic.is_(None)
        ).first()
        if not existing:
            db.add(Topic(
                user_id=user_id,
                name=parent,
                parent_topic=None,
                exam_weightage=1.0,
                past_paper_frequency=0
            ))
        for subtopic_name in hierarchy.get("subtopics", []):
            subtopic = str(subtopic_name).strip()
            if not subtopic:
                continue
            existing = db.query(Topic).filter(
                Topic.user_id == user_id,
                Topic.name == subtopic,
                Topic.parent_topic == parent
            ).first()
            if not existing:
                db.add(Topic(
                    user_id=user_id,
                    name=subtopic,
                    parent_topic=parent,
                    exam_weightage=1.0,
                    past_paper_frequency=0
                ))
    db.commit()
    return get_topics(user_id=user_id, db=db)


@app.post("/past-papers/extract/{user_id}")
def extract_past_paper_frequency(user_id: int, db: Session = Depends(get_db)):
    topics = db.query(Topic).filter(Topic.user_id == user_id).all()
    if not topics:
        return {"message": "Extract syllabus topics first.", "topics": []}

    documents = db.query(Document).filter(
        Document.user_id == user_id,
        Document.doc_type == "past_papers"
    ).all()
    if not documents:
        return {"message": "Upload a past-papers document first.", "topics": []}

    material = []
    for document in documents:
        pages = extract_text(document.file_path)
        for page in pages[:40]:
            material.append(
                f"Filename: {document.filename}\nPage: {page['page']}\n"
                f"{page['text'][:3000]}"
            )

    topic_names = sorted({topic.name for topic in topics}, key=len, reverse=True)
    prompt = f"""
Extract past-paper questions and map each question only to one listed topic.
Do not add topics not in the list. Mark uncertain mappings with confidence "low".
Count the number of questions mapped to each listed topic.
Return valid JSON only:
{{"frequency":{{"Topic name":3}}}}

TOPICS:
{json.dumps(topic_names)}

PAST-PAPER MATERIAL:
{"\n\n".join(material)[:30000]}
"""
    try:
        response = generate_text(prompt, temperature=0.1, max_tokens=2000)
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        data = json.loads(cleaned)
    except GeminiTemporaryUnavailable as error:
        frequency = {}
        combined_material = "\n".join(material).lower()
        for topic_name in topic_names:
            frequency[topic_name] = len(re.findall(
                re.escape(topic_name.lower()),
                combined_material
            ))
        data = {"frequency": frequency}
    except GeminiRequestError as error:
        raise HTTPException(status_code=502, detail=str(error))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=502,
            detail="Past-paper extraction returned invalid structured data."
        )

    frequency = data.get("frequency", {})
    maximum = max([int(value) for value in frequency.values()] or [0])
    for topic in topics:
        count = int(frequency.get(topic.name, 0))
        topic.past_paper_frequency = count
        topic.exam_weightage = round(
            1.0 + (count / maximum) if maximum else 1.0,
            2
        )
    db.commit()
    return get_topics(user_id=user_id, db=db)


@app.post("/revision-plan/generate")
def generate_revision_plan(
    request: RevisionPlanRequest,
    db: Session = Depends(get_db)
):
    if request.days_remaining < 1 or request.days_remaining > 365:
        raise HTTPException(status_code=400, detail="Days remaining must be between 1 and 365")
    if request.hours_per_day < 0.25 or request.hours_per_day > 24:
        raise HTTPException(status_code=400, detail="Hours per day must be between 0.25 and 24")

    user = db.query(User).filter(User.id == request.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    attempts = db.query(QuizAttempt).filter(
        QuizAttempt.user_id == request.user_id
    ).all()
    summary = {}
    for attempt in attempts:
        for topic_name, performance in (attempt.topic_performance or {}).items():
            record = summary.setdefault(topic_name, {"correct": 0, "total": 0})
            record["correct"] += performance.get("correct", 0)
            record["total"] += performance.get("total", 0)

    topics = db.query(Topic).filter(Topic.user_id == request.user_id).all()
    priority_items = []
    for topic in topics:
        record = summary.get(topic.name)
        if record and record["total"]:
            accuracy = record["correct"] / record["total"]
            status = "Weak" if accuracy < 0.5 else "Medium" if accuracy < 0.8 else "Strong"
        else:
            accuracy = 0.0
            status = "Not Attempted"
        if status == "Strong":
            continue
        weightage = topic.exam_weightage or 1.0
        frequency = topic.past_paper_frequency or 0
        priority = (1 - accuracy) * weightage * (1 + frequency * 0.2)
        priority_items.append({
            "topic": topic.name,
            "status": status,
            "priority": priority,
            "source": next(
                (document.filename for document in db.query(Document).filter(
                    Document.user_id == request.user_id,
                    Document.doc_type == "notes"
                ).all()),
                "Uploaded study material"
            )
        })

    listed_topic_names = {item["topic"].lower() for item in priority_items}
    note_source = next(
        (document.filename for document in db.query(Document).filter(
            Document.user_id == request.user_id,
            Document.doc_type == "notes"
        ).all()),
        "Uploaded study material"
    )
    for topic_name, record in summary.items():
        if topic_name.lower() in listed_topic_names:
            continue
        total = record["total"]
        accuracy = record["correct"] / total if total else 0.0
        status = (
            "Weak" if accuracy < 0.5
            else "Medium" if accuracy < 0.8
            else "Strong"
        )
        if status == "Strong":
            continue
        priority_items.append({
            "topic": topic_name,
            "status": status,
            "priority": 1 - accuracy,
            "source": note_source
        })

    priority_items.sort(key=lambda item: item["priority"], reverse=True)
    minutes_per_day = int(request.hours_per_day * 60)
    plan = []
    today = date.today()
    for day_offset in range(request.days_remaining):
        if not priority_items:
            break
        topic = priority_items[day_offset % len(priority_items)]
        duration = min(60, max(15, minutes_per_day))
        plan.append({
            "day": day_offset + 1,
            "date": (today + timedelta(days=day_offset)).isoformat(),
            "topic": topic["topic"],
            "task": f"Review and practice {topic['topic']} from uploaded material",
            "duration_minutes": duration,
            "status": topic["status"],
            "source": topic["source"]
        })

    total_allocated = sum(item["duration_minutes"] for item in plan)
    if total_allocated > request.days_remaining * minutes_per_day:
        raise HTTPException(status_code=500, detail="Revision plan exceeded the available study time")

    revision = RevisionPlan(
        user_id=request.user_id,
        plan=plan,
        days_remaining=request.days_remaining,
        hours_per_day=request.hours_per_day
    )
    db.add(revision)
    db.commit()
    db.refresh(revision)
    return {
        "plan_id": revision.id,
        "days_remaining": request.days_remaining,
        "hours_per_day": request.hours_per_day,
        "minutes_per_day": minutes_per_day,
        "plan": plan
    }