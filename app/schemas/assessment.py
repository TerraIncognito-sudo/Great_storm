from typing import Literal

from pydantic import BaseModel


class AssessmentAnswerCreate(BaseModel):
    category: str
    question_key: str
    answer_value: str


class CategoryScoreResult(BaseModel):
    category: str
    score: float
    severity: Literal["critical", "warning", "good"]
    gap_summary: str | None = None
