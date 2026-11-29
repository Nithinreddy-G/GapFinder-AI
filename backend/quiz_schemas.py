from pydantic import BaseModel
from typing import Dict


class QuizSubmission(BaseModel):
    quiz_id: int
    user_id: int | None = None
    answers: Dict[str, str]


class QuizResult(BaseModel):
    quiz_id: int
    total_questions: int
    correct_answers: int
    wrong_answers: int
    score: int
    percentage: float
    result: str