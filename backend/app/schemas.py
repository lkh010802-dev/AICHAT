# API 요청·응답 자료형
"""API 자료형"""

from typing import Literal

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    # 로그인 정보
    username: str = Field(min_length=3, max_length=30, pattern=r"^[\w가-힣.-]+$")
    password: str = Field(min_length=6, max_length=128)


class ChatCreate(BaseModel):
    # 채팅방 생성
    title: str | None = Field(default=None, max_length=80)
    kind: str = Field(default="chat", pattern=r"^(chat|preview|review|quiz|mistakes)$")


class ChatRename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class MessageCreate(BaseModel):
    # 메시지 입력
    content: str = Field(min_length=1, max_length=20_000)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class GuestMessageCreate(BaseModel):
    # 비로그인 메시지
    content: str = Field(min_length=1, max_length=20_000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)
    mode: str = Field(default="chat", pattern=r"^(chat|preview|review|quiz|mistakes)$")


class CodeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class QuizRequest(BaseModel):
    # 퀴즈 생성
    topic: str = Field(min_length=1, max_length=500)
    count: int = Field(default=5, ge=1, le=10)
    context: str = Field(default="", max_length=20_000)


class QuizQuestion(BaseModel):
    # 객관식 문제
    question: str
    # 구조화 응답 제약
    options: list[str]
    answer_index: int
    explanation: str


class SubjectiveQuestion(BaseModel):
    # 서술형 문제
    question: str
    answer: str
    grading_guide: str


class QuizResponse(BaseModel):
    title: str
    questions: list[QuizQuestion]
    subjective_questions: list[SubjectiveQuestion] = Field(default_factory=list)


class PreviewRequest(BaseModel):
    # 예습 생성
    topic: str = Field(min_length=1, max_length=500)
    level: str = Field(default="초급", max_length=50)


class PreviewResponse(BaseModel):
    # 예습 결과
    title: str
    overview: str
    prerequisites: list[str]
    key_points: list[str]
    study_plan: list[str]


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
