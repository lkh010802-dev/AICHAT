# API 서버·채팅·학습 도구
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Header, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic_settings import BaseSettings, SettingsConfigDict

from .schemas import (
    CodeSearchRequest,
    GuestMessageCreate,
    MessageCreate,
    PreviewResponse,
    QuizResponse,
)
from .database import (
    connect_db as _connect_db,
    create_session as _create_session,
    hash_password as _hash_password,
    init_db as _init_db,
    utc_now,
    verify_password as _verify_password,
)
from .utils import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    MAX_FILE_SIZE,
    calculate_expression as _calculate_expression,
    ensure_within_directory as _ensure_within_directory,
    sanitize_upload_filename as _sanitize_upload_filename,
)
from .services.ai import (
    build_chat_chain as _build_chat_chain,
    build_preview_chain as _build_preview_chain,
    build_quiz_chain as _build_quiz_chain,
)
from .services.cache import ExpiringCache
from .services.responses import normalize_preview_response, normalize_quiz_response
from .routes.auth import build_auth_router
from .routes.chats import build_chat_router
from .routes.documents import build_documents_router
from .routes.tools import build_tools_router
from .routes.mistakes import build_mistakes_router
from .routes.study import build_study_router

MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CHARS = 12_000
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7
# 메모리 캐시


BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "study_helper.db"
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
logger = logging.getLogger(__name__)
PREVIEW_CACHE = ExpiringCache[PreviewResponse]()
QUIZ_CACHE = ExpiringCache[QuizResponse]()


# 예습·퀴즈 캐시 키
def cache_key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


class Settings(BaseSettings):
    # 백엔드 기준 환경 파일
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str | None = None
    openai_model: str = "gpt-5-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


settings = Settings()

@asynccontextmanager
async def lifespan(_: FastAPI):
    # 서버 시작·종료
    init_db()
    yield


app = FastAPI(title="스터디메이트 API", version="0.2.0", lifespan=lifespan)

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



def sanitize_upload_filename(filename: str | None) -> str:
    return _sanitize_upload_filename(filename)


def ensure_within_directory(path: Path, directory: Path) -> Path:
    return _ensure_within_directory(path, directory)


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
    if chat["kind"] not in {"preview", "review", "quiz"}:
        raise HTTPException(status_code=400, detail="자료 검색은 복습방에서만 사용할 수 있습니다.")
    return chat


def get_vector_store(user_id: int, chat_id: int) -> Chroma:
    # 문서 벡터 저장소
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
    # 파일 문서화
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


def build_chat_chain(mode: str = "chat"):
    return _build_chat_chain(settings.openai_api_key, settings.openai_model, mode)


def build_quiz_chain():
    return _build_quiz_chain(settings.openai_api_key, settings.openai_model, QuizResponse)


def build_preview_chain():
    return _build_preview_chain(settings.openai_api_key, settings.openai_model, PreviewResponse)


def message_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(part.get("text", "") for part in value if isinstance(part, dict))
    return str(value)


def sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def compact_history(history: list[tuple[str, str]]) -> list[tuple[str, str]]:
    # 대화 길이 축약
    """Keep recent context bounded so long-running chats do not grow tokens forever."""
    selected: list[tuple[str, str]] = []
    total_chars = 0
    for role, content in reversed(history):
        text = str(content).strip()
        if not text:
            continue
        remaining = MAX_HISTORY_CHARS - total_chars
        if remaining <= 0:
            break
        text = text[-remaining:]
        selected.append((role, text))
        total_chars += len(text)
        if len(selected) >= MAX_HISTORY_MESSAGES:
            break
    return list(reversed(selected))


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


def calculate_expression(expression: str) -> str:
    return _calculate_expression(expression)


def connect_db() -> sqlite3.Connection:
    return _connect_db(DB_PATH)


def init_db() -> None:
    _init_db(DB_PATH)


def hash_password(password: str) -> str:
    return _hash_password(password)


def verify_password(password: str, stored: str) -> bool:
    return _verify_password(password, stored)


def create_session(connection: sqlite3.Connection, user_id: int) -> str:
    return _create_session(connection, user_id)


def get_current_user(authorization: str | None) -> sqlite3.Row:
    # 인증 사용자 확인
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="로그인이 필요합니다.")

    token = authorization.removeprefix("Bearer ").strip()
    issued_after = (datetime.now(timezone.utc) - timedelta(seconds=SESSION_TTL_SECONDS)).isoformat()
    with connect_db() as connection:
        user = connection.execute(
            """
            SELECT users.id, users.username
            FROM users JOIN sessions ON sessions.user_id = users.id
            WHERE sessions.token = ? AND sessions.created_at >= ?
            """,
            (token, issued_after),
        ).fetchone()
        if user is None:
            connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="유효하지 않은 로그인입니다.")
    return user


app.include_router(build_auth_router(connect_db, hash_password, verify_password, create_session, get_current_user, utc_now))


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


@app.get("/health")
async def health() -> dict[str, str]:
    # 상태 확인
    return {"status": "ok", "service": "study-helper-api"}


@app.post("/guest/message")
async def guest_message(payload: GuestMessageCreate) -> dict[str, str]:
    # 비로그인 채팅
    history = compact_history([("human" if item.role == "user" else "ai", item.content) for item in payload.history])
    try:
        chain = build_chat_chain(payload.mode)
        response = await chain.ainvoke({"history": history, "context": "", "input": payload.content})
        content = message_content(response.content).strip()
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("guest response failed")
        raise HTTPException(status_code=502, detail="AI 응답을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.") from error
    if not content:
        raise HTTPException(status_code=502, detail="AI가 빈 답변을 반환했습니다.")
    return {"role": "assistant", "content": content}


@app.post("/guest/message/stream")
async def guest_message_stream(payload: GuestMessageCreate) -> StreamingResponse:
    # 비로그인 스트리밍
    history = compact_history([("human" if item.role == "user" else "ai", item.content) for item in payload.history])
    chain = build_chat_chain(payload.mode)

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
    # 로그인 스트리밍
    user = get_current_user(authorization)
    chat = get_owned_chat(chat_id, user["id"])
    with connect_db() as connection:
        previous_rows = connection.execute(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id",
            (chat_id,),
        ).fetchall()
    history = compact_history([("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows])
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] in {"preview", "review", "quiz"}:
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    chain = build_chat_chain(chat["kind"])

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


def get_owned_chat(chat_id: int, user_id: int) -> sqlite3.Row:
    with connect_db() as connection:
        row = connection.execute(
            "SELECT * FROM chats WHERE id = ? AND user_id = ?",
            (chat_id, user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
    return row


app.include_router(build_chat_router(connect_db, get_current_user, get_owned_chat, chat_to_dict, utc_now))
app.include_router(build_documents_router(connect_db, get_current_user, get_review_chat, get_vector_store, search_code_documents))
app.include_router(build_tools_router(settings.openai_api_key, settings.openai_model, calculate_expression, extract_web_sources))
app.include_router(build_mistakes_router(connect_db, get_current_user, utc_now))
app.include_router(build_study_router(build_quiz_chain, build_preview_chain, normalize_quiz_response, normalize_preview_response, cache_key, QUIZ_CACHE, PREVIEW_CACHE, get_current_user, get_review_chat, retrieve_review_context))


# 자료 업로드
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

        try:
            with connect_db() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO documents(user_id, chat_id, filename, stored_path, chunk_count, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (user["id"], chat_id, original_name, str(stored_path), len(chunks), utc_now()),
                )
        except Exception as error:
            # DB 저장 실패 정리
            stored_path.unlink(missing_ok=True)
            logger.exception("document metadata save failed: chat_id=%s filename=%s", chat_id, original_name)
            raise HTTPException(status_code=500, detail="업로드 정보 저장에 실패했습니다.") from error
        uploaded.append({"id": cursor.lastrowid, "filename": original_name, "chunk_count": len(chunks)})
    return uploaded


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

    history = compact_history([("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows])
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] in {"preview", "review", "quiz"}:
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    try:
        chain = build_chat_chain(chat["kind"])
        response = await chain.ainvoke({"history": history, "context": context, "input": payload.content})
        assistant_content = message_content(response.content).strip()
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("chat response failed: chat_id=%s", chat_id)
        raise HTTPException(status_code=502, detail="AI 응답을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.") from error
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
