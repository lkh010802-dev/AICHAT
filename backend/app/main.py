from __future__ import annotations

import hashlib
import hmac
import json
import ast
import logging
import math
import operator
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Header, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "study_helper.db"
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    # Resolve the environment file from the backend project directory rather
    # than the process working directory.  This keeps the API key available
    # when Uvicorn is launched by a desktop task runner or another directory.
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str | None = None
    openai_model: str = "gpt-5-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


settings = Settings()

CHAT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "당신은 한국어로 답변하는 친절한 AI 수업 도우미입니다. "
            "학생의 질문을 정확하고 이해하기 쉽게 설명하고, 필요한 경우 짧은 예시와 단계별 풀이를 제공합니다. "
            "확실하지 않은 내용은 추측하지 말고 모른다고 말합니다. "
            "참고 자료가 제공되면 자료를 우선 근거로 사용하고, 자료에 없는 내용은 자료에 없다고 밝혀주세요.",
        ),
        MessagesPlaceholder(variable_name="history"),
        ("human", "참고 자료:\n{context}\n\n질문:\n{input}"),
    ]
)

app = FastAPI(title="스터디메이트 API", version="0.2.0")

def parse_cors_origins(value: str) -> list[str]:
    origins = [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
    return [origin for origin in origins if origin != "*"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    options: list[str] = Field(min_length=4, max_length=4)
    answer_index: int = Field(ge=0, le=3)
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


ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md", ".py"}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_FILENAME_LENGTH = 120


def sanitize_upload_filename(filename: str | None) -> str:
    candidate = Path((filename or "").replace("\\", "/")).name
    if not candidate or candidate in {".", ".."}:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    if len(candidate) > MAX_FILENAME_LENGTH:
        raise HTTPException(status_code=400, detail="파일 이름은 120자 이하로 입력해 주세요.")
    if any(ord(character) < 32 for character in candidate):
        raise HTTPException(status_code=400, detail="파일 이름에 사용할 수 없는 문자가 있습니다.")

    extension = Path(candidate).suffix.lower()
    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise HTTPException(status_code=400, detail="PDF, TXT, MD, PY 파일만 업로드할 수 있습니다.")

    safe_name = re.sub(r"[^0-9A-Za-z가-힣._() -]", "_", candidate).strip(" .")
    if not safe_name or safe_name in {".", ".."} or Path(safe_name).suffix.lower() != extension:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    return safe_name


def ensure_within_directory(path: Path, directory: Path) -> Path:
    resolved_path = path.resolve()
    resolved_directory = directory.resolve()
    if resolved_path.parent != resolved_directory:
        raise HTTPException(status_code=400, detail="파일 저장 경로가 올바르지 않습니다.")
    return resolved_path


def message_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_sources = data.pop("sources_json", None)
    try:
        data["sources"] = json.loads(raw_sources) if raw_sources else []
    except json.JSONDecodeError:
        data["sources"] = []
    return data


def get_review_chat(chat_id: int, user_id: int) -> sqlite3.Row:
    chat = get_owned_chat(chat_id, user_id)
    if chat["kind"] != "review":
        raise HTTPException(status_code=400, detail="자료 검색은 복습방에서만 사용할 수 있습니다.")
    return chat


def get_vector_store(user_id: int, chat_id: int) -> Chroma:
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    embeddings = OpenAIEmbeddings(
        api_key=settings.openai_api_key,
        model=settings.openai_embedding_model,
    )
    return Chroma(
        collection_name=f"review_{user_id}_{chat_id}",
        embedding_function=embeddings,
        persist_directory=str(CHROMA_DIR),
    )


def load_file_documents(path: Path):
    if path.suffix.lower() == ".pdf":
        return PyPDFLoader(str(path)).load()
    return TextLoader(str(path), encoding="utf-8", autodetect_encoding=True).load()


def retrieve_review_context(user_id: int, chat_id: int, query: str) -> tuple[str, list[dict[str, Any]]]:
    with connect_db() as connection:
        document_count = connection.execute(
            "SELECT COUNT(*) AS count FROM documents WHERE user_id = ? AND chat_id = ?",
            (user_id, chat_id),
        ).fetchone()["count"]
    if document_count == 0:
        return "", []

    vector_store = get_vector_store(user_id, chat_id)
    documents = vector_store.similarity_search(query, k=4)
    context_parts: list[str] = []
    sources: list[dict[str, Any]] = []
    seen_sources: set[tuple[str, int | None]] = set()
    for document in documents:
        metadata = document.metadata or {}
        filename = metadata.get("filename", metadata.get("source", "자료"))
        page = metadata.get("page")
        page_number = int(page) + 1 if isinstance(page, int) else None
        source_key = (filename, page_number)
        if source_key not in seen_sources:
            sources.append({"filename": filename, "page": page_number})
            seen_sources.add(source_key)
        location = f"{filename} {f'(p. {page_number})' if page_number else ''}".strip()
        context_parts.append(f"[{location}]\n{document.page_content}")
    return "\n\n".join(context_parts), sources


def search_code_documents(user_id: int, chat_id: int, query: str) -> list[dict[str, Any]]:
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT filename, stored_path FROM documents WHERE user_id = ? AND chat_id = ? AND lower(filename) LIKE '%.py'",
            (user_id, chat_id),
        ).fetchall()

    results: list[dict[str, Any]] = []
    lowered_query = query.casefold()
    for row in rows:
        path = Path(row["stored_path"])
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for index, line in enumerate(lines):
            if lowered_query not in line.casefold():
                continue
            start = max(0, index - 2)
            end = min(len(lines), index + 3)
            results.append(
                {
                    "filename": row["filename"],
                    "line": index + 1,
                    "snippet": "\n".join(f"{number + 1}: {lines[number]}" for number in range(start, end)),
                }
            )
            if len(results) >= 20:
                return results
    return results


def build_chat_chain():
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    model = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        temperature=0.2,
    )
    return CHAT_PROMPT | model


def build_quiz_chain():
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "당신은 한국어 교육용 퀴즈 출제자입니다. 학생이 이해했는지 확인할 수 있는 객관식 문제를 만드세요. "
                "각 문제에는 서로 다른 선택지 4개, 정답 인덱스(0부터 시작), 짧은 해설을 포함해야 합니다. "
                "참고 자료가 있으면 자료의 내용만 근거로 출제하세요.",
            ),
            (
                "human",
                "주제: {topic}\n문제 수: {count}\n참고 자료:\n{context}",
            ),
        ]
    )
    model = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        temperature=0.3,
    )
    return prompt | model.with_structured_output(QuizResponse)


def build_preview_chain():
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "당신은 한국어로 설명하는 친절한 예습 코치입니다. 학생이 곧 배울 주제를 이해할 수 있도록 "
                "개요, 선수지식, 핵심 개념, 추천 학습 순서를 구체적이고 짧게 작성하세요. "
                "학생이 바로 따라 할 수 있는 순서로 작성하고, 모르는 내용은 추측하지 마세요.",
            ),
            (
                "human",
                "학습 주제: {topic}\n학생 수준: {level}",
            ),
        ]
    )
    model = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        temperature=0.3,
    )
    return prompt | model.with_structured_output(PreviewResponse)


def message_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(part.get("text", "") for part in value if isinstance(part, dict))
    return str(value)


def sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def extract_web_sources(response: Any) -> list[dict[str, str]]:
    payload = response.model_dump() if hasattr(response, "model_dump") else {}
    sources: list[dict[str, str]] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            url = value.get("url")
            title = value.get("title") or value.get("url")
            if isinstance(url, str) and url.startswith(("http://", "https://")) and isinstance(title, str):
                if not any(item["url"] == url for item in sources):
                    sources.append({"title": title, "url": url})
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(payload.get("output", payload))
    return sources[:20]


CALCULATOR_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def evaluate_calculator_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = evaluate_calculator_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in CALCULATOR_OPERATORS:
        left = evaluate_calculator_node(node.left)
        right = evaluate_calculator_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 20:
            raise ValueError("거듭제곱은 20 이하만 계산할 수 있습니다.")
        return CALCULATOR_OPERATORS[type(node.op)](left, right)
    raise ValueError("숫자와 +, -, *, /, //, %, ** 연산만 사용할 수 있습니다.")


def calculate_expression(expression: str) -> str:
    tree = ast.parse(expression.strip(), mode="eval")
    value = evaluate_calculator_node(tree.body)
    if not math.isfinite(float(value)):
        raise ValueError("계산 결과가 너무 크거나 유효하지 않습니다.")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f"{value:.12g}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with connect_db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                sources_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mistakes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic TEXT NOT NULL,
                question TEXT NOT NULL,
                user_answer TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                explanation TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        try:
            connection.execute("ALTER TABLE messages ADD COLUMN sources_json TEXT")
        except sqlite3.OperationalError:
            pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_session(connection: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO sessions(token, user_id, created_at) VALUES (?, ?, ?)",
        (token, user_id, utc_now()),
    )
    return token


def get_current_user(authorization: str | None) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="로그인이 필요합니다.")

    token = authorization.removeprefix("Bearer ").strip()
    with connect_db() as connection:
        user = connection.execute(
            """
            SELECT users.id, users.username
            FROM users JOIN sessions ON sessions.user_id = users.id
            WHERE sessions.token = ?
            """,
            (token,),
        ).fetchone()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="유효하지 않은 로그인입니다.")
    return user


def chat_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": row["kind"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def persist_chat_exchange(
    chat_id: int,
    content: str,
    assistant_content: str,
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    now = utc_now()
    with connect_db() as connection:
        user_cursor = connection.execute(
            "INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'user', ?, ?, ?)",
            (chat_id, content, "[]", now),
        )
        assistant_cursor = connection.execute(
            "INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'assistant', ?, ?, ?)",
            (chat_id, assistant_content, json.dumps(sources, ensure_ascii=False), utc_now()),
        )
        connection.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (utc_now(), chat_id))
        chat = connection.execute("SELECT title FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if chat and chat["title"] == "새 채팅":
            auto_title = " ".join(content.strip().split())[:30]
            connection.execute("UPDATE chats SET title = ? WHERE id = ?", (auto_title or "새 채팅", chat_id))
        user_row = connection.execute(
            "SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?",
            (user_cursor.lastrowid,),
        ).fetchone()
        assistant_row = connection.execute(
            "SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?",
            (assistant_cursor.lastrowid,),
        ).fetchone()
    return {"user_message": message_to_dict(user_row), "assistant_message": message_to_dict(assistant_row)}


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "study-helper-api"}


@app.post("/tools/quiz", response_model=QuizResponse)
async def generate_quiz(payload: QuizRequest) -> QuizResponse:
    chain = build_quiz_chain()
    result = await chain.ainvoke(
        {"topic": payload.topic, "count": payload.count, "context": payload.context or "(참고 자료 없음)"}
    )
    return result


@app.post("/chats/{chat_id}/quiz", response_model=QuizResponse)
async def generate_review_quiz(
    chat_id: int,
    payload: QuizRequest,
    authorization: str | None = Header(default=None),
) -> QuizResponse:
    user = get_current_user(authorization)
    get_review_chat(chat_id, user["id"])
    context, _ = retrieve_review_context(user["id"], chat_id, payload.topic.strip())
    chain = build_quiz_chain()
    result = await chain.ainvoke(
        {
            "topic": payload.topic,
            "count": payload.count,
            "context": context or payload.context or "(참고 자료 없음)",
        }
    )
    return result


@app.post("/tools/preview", response_model=PreviewResponse)
async def generate_preview(payload: PreviewRequest) -> PreviewResponse:
    chain = build_preview_chain()
    result = await chain.ainvoke({"topic": payload.topic, "level": payload.level})
    return result


@app.post("/tools/web-search", response_model=WebSearchResponse)
async def web_search(payload: WebSearchRequest) -> WebSearchResponse:
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    try:
        response = await client.responses.create(
            model=settings.openai_model,
            tools=[{"type": "web_search"}],
            input=(
                "한국어로 답변하세요. 다음 학습 질문을 신뢰할 수 있는 최신 웹 자료를 참고해 "
                "핵심만 설명하고, 답변에 사용한 출처를 남겨 주세요.\n\n질문: " + payload.query.strip()
            ),
        )
    except Exception:
        logger.exception("web search failed")
        raise HTTPException(status_code=502, detail="웹 검색 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.")
    answer = (response.output_text or "").strip()
    if not answer:
        raise HTTPException(status_code=502, detail="웹 검색 결과가 비어 있습니다.")
    return WebSearchResponse(answer=answer, sources=extract_web_sources(response))


@app.post("/tools/calculator", response_model=CalculatorResponse)
async def calculator(payload: CalculatorRequest) -> CalculatorResponse:
    expression = payload.expression.strip()
    try:
        result = calculate_expression(expression)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        raise HTTPException(status_code=400, detail="계산할 수 없는 수식입니다. 지원되는 연산자를 확인해 주세요.")
    return CalculatorResponse(expression=expression, result=result)


@app.get("/mistakes")
async def list_mistakes(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT id, topic, question, user_answer, correct_answer, explanation, created_at "
            "FROM mistakes WHERE user_id = ? ORDER BY id DESC",
            (user["id"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/mistakes")
async def create_mistake(payload: MistakeCreate, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    with connect_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO mistakes(user_id, topic, question, user_answer, correct_answer, explanation, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                payload.topic.strip(),
                payload.question.strip(),
                payload.user_answer.strip(),
                payload.correct_answer.strip(),
                payload.explanation.strip(),
                utc_now(),
            ),
        )
        row = connection.execute(
            "SELECT id, topic, question, user_answer, correct_answer, explanation, created_at "
            "FROM mistakes WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


@app.delete("/mistakes/{mistake_id}")
async def delete_mistake(mistake_id: int, authorization: str | None = Header(default=None)) -> dict[str, bool]:
    user = get_current_user(authorization)
    with connect_db() as connection:
        row = connection.execute(
            "SELECT id FROM mistakes WHERE id = ? AND user_id = ?",
            (mistake_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="오답노트를 찾을 수 없습니다.")
        connection.execute("DELETE FROM mistakes WHERE id = ? AND user_id = ?", (mistake_id, user["id"]))
    return {"ok": True}


@app.post("/guest/message")
async def guest_message(payload: GuestMessageCreate) -> dict[str, str]:
    history = [("human" if item.role == "user" else "ai", item.content) for item in payload.history]
    chain = build_chat_chain()
    response = await chain.ainvoke({"history": history, "context": "", "input": payload.content})
    content = message_content(response.content).strip()
    if not content:
        raise HTTPException(status_code=502, detail="AI가 빈 답변을 반환했습니다.")
    return {"role": "assistant", "content": content}


@app.post("/guest/message/stream")
async def guest_message_stream(payload: GuestMessageCreate) -> StreamingResponse:
    history = [("human" if item.role == "user" else "ai", item.content) for item in payload.history]
    chain = build_chat_chain()

    async def event_stream():
        parts: list[str] = []
        try:
            async for chunk in chain.astream({"history": history, "context": "", "input": payload.content}):
                delta = message_content(getattr(chunk, "content", chunk))
                if delta:
                    parts.append(delta)
                    yield sse_event({"type": "delta", "content": delta})
            content = "".join(parts).strip()
            if not content:
                yield sse_event({"type": "error", "message": "AI가 빈 응답을 반환했습니다."})
            else:
                yield sse_event({"type": "done", "assistant_message": {"role": "assistant", "content": content}})
        except Exception:
            logger.exception("guest streaming response failed")
            yield sse_event({"type": "error", "message": "AI 응답 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/chats/{chat_id}/messages/stream")
async def add_stream_message(chat_id: int, payload: MessageCreate, authorization: str | None = Header(default=None)) -> StreamingResponse:
    user = get_current_user(authorization)
    chat = get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        previous_rows = connection.execute(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id",
            (chat_id,),
        ).fetchall()
    history = [("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows]
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] == "review":
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    chain = build_chat_chain()

    async def event_stream():
        parts: list[str] = []
        try:
            async for chunk in chain.astream({"history": history, "context": context, "input": payload.content}):
                delta = message_content(getattr(chunk, "content", chunk))
                if delta:
                    parts.append(delta)
                    yield sse_event({"type": "delta", "content": delta})
            assistant_content = "".join(parts).strip()
            if not assistant_content:
                yield sse_event({"type": "error", "message": "AI가 빈 응답을 반환했습니다."})
                return
            result = persist_chat_exchange(chat_id, payload.content, assistant_content, sources)
            yield sse_event({"type": "done", **result})
        except Exception:
            logger.exception("chat streaming response failed: chat_id=%s", chat_id)
            yield sse_event({"type": "error", "message": "AI 응답 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/auth/signup")
async def signup(payload: Credentials) -> dict[str, Any]:
    with connect_db() as connection:
        try:
            cursor = connection.execute(
                "INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
                (payload.username, hash_password(payload.password), utc_now()),
            )
        except sqlite3.IntegrityError as error:
            raise HTTPException(status_code=409, detail="이미 사용 중인 사용자명입니다.") from error
        token = create_session(connection, cursor.lastrowid)
    return {"token": token, "user": {"id": cursor.lastrowid, "username": payload.username}}


@app.post("/auth/login")
async def login(payload: Credentials) -> dict[str, Any]:
    with connect_db() as connection:
        user = connection.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (payload.username,),
        ).fetchone()
        if user is None or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="사용자명 또는 비밀번호가 올바르지 않습니다.")
        token = create_session(connection, user["id"])
    return {"token": token, "user": {"id": user["id"], "username": user["username"]}}


@app.get("/auth/me")
async def me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    return {"id": user["id"], "username": user["username"]}


@app.post("/auth/logout")
async def logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        with connect_db() as connection:
            connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"ok": True}


@app.get("/chats")
async def list_chats(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC",
            (user["id"],),
        ).fetchall()
    return [chat_to_dict(row) for row in rows]


@app.post("/chats")
async def create_chat(payload: ChatCreate, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    now = utc_now()
    title = payload.title or "새 채팅"
    with connect_db() as connection:
        cursor = connection.execute(
            "INSERT INTO chats(user_id, title, kind, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (user["id"], title, payload.kind, now, now),
        )
        row = connection.execute("SELECT * FROM chats WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return chat_to_dict(row)


def get_owned_chat(chat_id: int, user_id: int) -> sqlite3.Row:
    with connect_db() as connection:
        row = connection.execute(
            "SELECT * FROM chats WHERE id = ? AND user_id = ?",
            (chat_id, user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
    return row


@app.patch("/chats/{chat_id}")
async def rename_chat(chat_id: int, payload: ChatRename, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        connection.execute(
            "UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (payload.title.strip(), utc_now(), chat_id, user["id"]),
        )
        row = connection.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    return chat_to_dict(row)


@app.delete("/chats/{chat_id}")
async def delete_chat(chat_id: int, authorization: str | None = Header(default=None)) -> dict[str, bool]:
    user = get_current_user(authorization)
    get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        connection.execute("DELETE FROM chats WHERE id = ? AND user_id = ?", (chat_id, user["id"]))
    return {"ok": True}


@app.get("/chats/{chat_id}/documents")
async def list_documents(chat_id: int, authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    get_review_chat(chat_id, user["id"])
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT id, filename, chunk_count, created_at FROM documents WHERE user_id = ? AND chat_id = ? ORDER BY id DESC",
            (user["id"], chat_id),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/documents")
async def list_all_documents(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    with connect_db() as connection:
        rows = connection.execute(
            """
            SELECT documents.id, documents.chat_id, documents.filename, documents.chunk_count,
                   documents.created_at, chats.title AS chat_title
            FROM documents JOIN chats ON chats.id = documents.chat_id
            WHERE documents.user_id = ?
            ORDER BY documents.id DESC
            """,
            (user["id"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/chats/{chat_id}/documents")
async def upload_documents(
    chat_id: int,
    files: list[UploadFile] = File(...),
    authorization: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    get_review_chat(chat_id, user["id"])
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="한 번에 최대 10개 파일까지 업로드할 수 있습니다.")
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="파일 임베딩을 위해 OPENAI_API_KEY가 필요합니다.")

    vector_store = get_vector_store(user["id"], chat_id)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=900,
        chunk_overlap=150,
        separators=["\n\n", "\n", " ", ""],
    )
    target_dir = UPLOAD_DIR / str(user["id"]) / str(chat_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    uploaded: list[dict[str, Any]] = []

    for upload in files:
        original_name = sanitize_upload_filename(upload.filename)
        extension = Path(original_name).suffix.lower()
        if not original_name or extension not in ALLOWED_DOCUMENT_EXTENSIONS:
            raise HTTPException(status_code=400, detail="PDF, TXT, MD, PY 파일만 업로드할 수 있습니다.")
        content = await upload.read()
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="파일 하나의 크기는 10MB 이하만 가능합니다.")

        stored_path = ensure_within_directory(target_dir / f"{secrets.token_hex(8)}_{original_name}", target_dir)
        stored_path.write_bytes(content)
        try:
            source_documents = load_file_documents(stored_path)
            chunks = splitter.split_documents(source_documents)
            for chunk in chunks:
                chunk.metadata.update({"filename": original_name, "chat_id": chat_id, "user_id": user["id"]})
            ids = [f"{user['id']}_{chat_id}_{secrets.token_hex(8)}_{index}" for index in range(len(chunks))]
            if chunks:
                vector_store.add_documents(chunks, ids=ids)
        except Exception:
            stored_path.unlink(missing_ok=True)
            logger.exception("document processing failed: chat_id=%s filename=%s", chat_id, original_name)
            raise HTTPException(status_code=400, detail="파일 처리 중 오류가 발생했습니다. 파일 형식이나 내용을 확인해 주세요.")

        with connect_db() as connection:
            cursor = connection.execute(
                """
                INSERT INTO documents(user_id, chat_id, filename, stored_path, chunk_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user["id"], chat_id, original_name, str(stored_path), len(chunks), utc_now()),
            )
        uploaded.append({"id": cursor.lastrowid, "filename": original_name, "chunk_count": len(chunks)})
    return uploaded


@app.post("/chats/{chat_id}/code-search")
async def code_search(
    chat_id: int,
    payload: CodeSearchRequest,
    authorization: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    get_review_chat(chat_id, user["id"])
    return search_code_documents(user["id"], chat_id, payload.query.strip())


@app.get("/chats/{chat_id}/messages")
async def list_messages(chat_id: int, authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = get_current_user(authorization)
    get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT id, role, content, sources_json, created_at FROM messages WHERE chat_id = ? ORDER BY id",
            (chat_id,),
        ).fetchall()
    return [message_to_dict(row) for row in rows]


@app.post("/chats/{chat_id}/messages")
async def add_message(chat_id: int, payload: MessageCreate, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    chat = get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        previous_rows = connection.execute(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id",
            (chat_id,),
        ).fetchall()

    history = [("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows]
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] == "review":
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    chain = build_chat_chain()
    response = await chain.ainvoke({"history": history, "context": context, "input": payload.content})
    assistant_content = message_content(response.content).strip()
    if not assistant_content:
        raise HTTPException(status_code=502, detail="AI가 빈 답변을 반환했습니다.")

    now = utc_now()
    with connect_db() as connection:
        user_cursor = connection.execute(
            "INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'user', ?, ?, ?)",
            (chat_id, payload.content, "[]", now),
        )
        assistant_cursor = connection.execute(
            "INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'assistant', ?, ?, ?)",
            (chat_id, assistant_content, json.dumps(sources, ensure_ascii=False), utc_now()),
        )
        connection.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (utc_now(), chat_id))
        if chat["title"] == "새 채팅":
            auto_title = " ".join(payload.content.strip().split())[:30]
            connection.execute("UPDATE chats SET title = ? WHERE id = ?", (auto_title or "새 채팅", chat_id))
        user_row = connection.execute(
            "SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?",
            (user_cursor.lastrowid,),
        ).fetchone()
        assistant_row = connection.execute(
            "SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?",
            (assistant_cursor.lastrowid,),
        ).fetchone()
    return {"user_message": message_to_dict(user_row), "assistant_message": message_to_dict(assistant_row)}
