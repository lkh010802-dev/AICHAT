"""HTTP request/response models used by the Study Helper API."""

from typing import Literal

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[\w가-힣.-]+$")
    password: str = Field(min_length=6, max_length=128)


class ChatCreate(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    kind: str = Field(default="chat", pattern=r"^(chat|preview|review|quiz|mistakes)$")


class ChatRename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class GuestMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)


class CodeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class QuizRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    count: int = Field(default=5, ge=1, le=10)
    context: str = Field(default="", max_length=20_000)


class QuizQuestion(BaseModel):
    question: str
    question_type: Literal["multiple_choice", "short_answer"] = "multiple_choice"
    options: list[str] = Field(default_factory=list, max_length=4)
    answer_index: int | None = Field(default=None, ge=0, le=3)
    answer: str = ""
    explanation: str


class QuizResponse(BaseModel):
    title: str
    questions: list[QuizQuestion]


class PreviewRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    level: str = Field(default="초급", max_length=50)


class PreviewResponse(BaseModel):
    title: str
    overview: str
    prerequisites: list[str] = Field(min_length=1, max_length=8)
    key_points: list[str] = Field(min_length=1, max_length=8)
    study_plan: list[str] = Field(min_length=1, max_length=8)
    next_topics: list[str] = Field(default_factory=list, max_length=6)
    teacher_tip: str = ""


class WebSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)


class WebSource(BaseModel):
    title: str
    url: str


class WebSearchResponse(BaseModel):
    answer: str
    sources: list[WebSource] = Field(default_factory=list, max_length=20)


class CalculatorRequest(BaseModel):
    expression: str = Field(min_length=1, max_length=200)


class CalculatorResponse(BaseModel):
    expression: str
    result: str


class MistakeCreate(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    question: str = Field(min_length=1, max_length=5_000)
    user_answer: str = Field(min_length=1, max_length=1_000)
    correct_answer: str = Field(min_length=1, max_length=1_000)
    explanation: str = Field(min_length=1, max_length=5_000)
