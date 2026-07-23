from __future__ import annotations

import json
import ast
import hashlib
import logging
import math
import operator
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from openai import AsyncOpenAI
from .models import (
    CalculatorRequest,
    CalculatorResponse,
    ChatCreate,
    ChatRename,
    CodeSearchRequest,
    Credentials,
    GuestMessageCreate,
    HistoryMessage,
    MessageCreate,
    MistakeCreate,
    PreviewRequest,
    PreviewResponse,
    QuizRequest,
    QuizResponse,
    WebSearchRequest,
    WebSearchResponse,
)
from .prompts import MODE_GUIDANCE, build_chat_chain, build_preview_chain, build_quiz_chain
from . import core
from .core import (
    CHROMA_DIR,
    UPLOAD_DIR,
    chat_to_dict,
    connect_db,
    create_session,
    ensure_within_directory,
    get_current_user,
    get_owned_chat,
    hash_password,
    init_db,
    message_to_dict,
    parse_cors_origins,
    persist_chat_exchange,
    sanitize_upload_filename,
    settings,
    utc_now,
    verify_password,
)


logger = logging.getLogger(__name__)
# Backward-compatible aliases used by local tests and desktop tooling.  The
# startup hook syncs overrides into the core service before opening SQLite.
DB_PATH = core.DB_PATH
UPLOAD_DIR = core.UPLOAD_DIR
CHROMA_DIR = core.CHROMA_DIR

app = FastAPI(title="스터디메이트 API", version="0.2.0")


app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md", ".py"}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_HISTORY_MESSAGES = 12
RAG_TOP_K = 3
RAG_CHUNK_SIZE = 750
RAG_CHUNK_OVERLAP = 100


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
    documents = vector_store.similarity_search(query, k=RAG_TOP_K)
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


@app.on_event("startup")
def startup() -> None:
    core.DB_PATH = DB_PATH
    core.UPLOAD_DIR = UPLOAD_DIR
    core.CHROMA_DIR = CHROMA_DIR
    init_db()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "study-helper-api"}


@app.post("/tools/quiz", response_model=QuizResponse)
async def generate_quiz(payload: QuizRequest) -> QuizResponse:
    chain = build_quiz_chain(settings)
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
    chain = build_quiz_chain(settings)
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
    chain = build_preview_chain(settings)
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
    history = [("human" if item.role == "user" else "ai", item.content) for item in payload.history[-MAX_HISTORY_MESSAGES:]]
    chain = build_chat_chain(settings)
    response = await chain.ainvoke({"history": history, "context": "", "input": payload.content, "mode_guidance": MODE_GUIDANCE["chat"]})
    content = message_content(response.content).strip()
    if not content:
        raise HTTPException(status_code=502, detail="AI가 빈 답변을 반환했습니다.")
    return {"role": "assistant", "content": content}


@app.post("/guest/message/stream")
async def guest_message_stream(payload: GuestMessageCreate) -> StreamingResponse:
    history = [("human" if item.role == "user" else "ai", item.content) for item in payload.history[-MAX_HISTORY_MESSAGES:]]
    chain = build_chat_chain(settings)

    async def event_stream():
        parts: list[str] = []
        try:
            async for chunk in chain.astream({"history": history, "context": "", "input": payload.content, "mode_guidance": MODE_GUIDANCE["chat"]}):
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
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, MAX_HISTORY_MESSAGES),
        ).fetchall()
    previous_rows = list(reversed(previous_rows))
    history = [("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows]
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] == "review":
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    chain = build_chat_chain(settings)

    async def event_stream():
        parts: list[str] = []
        try:
            async for chunk in chain.astream({"history": history, "context": context, "input": payload.content, "mode_guidance": MODE_GUIDANCE.get(chat["kind"], MODE_GUIDANCE["chat"])}):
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
        chunk_size=RAG_CHUNK_SIZE,
        chunk_overlap=RAG_CHUNK_OVERLAP,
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
        content_hash = hashlib.sha256(content).hexdigest()
        with connect_db() as connection:
            existing = connection.execute(
                "SELECT id, filename, chunk_count FROM documents WHERE user_id = ? AND chat_id = ? AND content_hash = ?",
                (user["id"], chat_id, content_hash),
            ).fetchone()
        if existing:
            uploaded.append({"id": existing["id"], "filename": existing["filename"], "chunk_count": existing["chunk_count"], "deduplicated": True})
            continue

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
                INSERT INTO documents(user_id, chat_id, filename, stored_path, content_hash, chunk_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user["id"], chat_id, original_name, str(stored_path), content_hash, len(chunks), utc_now()),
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
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, MAX_HISTORY_MESSAGES),
        ).fetchall()

    previous_rows = list(reversed(previous_rows))
    history = [("human" if row["role"] == "user" else "ai", row["content"]) for row in previous_rows]
    context = ""
    sources: list[dict[str, Any]] = []
    if chat["kind"] == "review":
        context, sources = retrieve_review_context(user["id"], chat_id, payload.content)
    chain = build_chat_chain(settings)
    response = await chain.ainvoke({"history": history, "context": context, "input": payload.content, "mode_guidance": MODE_GUIDANCE.get(chat["kind"], MODE_GUIDANCE["chat"])})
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
