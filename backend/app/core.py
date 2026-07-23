"""Configuration, validation, SQLite, and authentication services."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "study_helper.db"
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str | None = None
    openai_model: str = "gpt-5-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_max_output_tokens: int = 1400
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


settings = Settings()


def parse_cors_origins(value: str) -> list[str]:
    origins = [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
    return [origin for origin in origins if origin != "*"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_upload_filename(filename: str | None) -> str:
    candidate = Path((filename or "").replace("\\", "/")).name
    if not candidate or candidate in {".", ".."}:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    if len(candidate) > 120:
        raise HTTPException(status_code=400, detail="파일 이름은 120자 이하로 입력해 주세요.")
    if any(ord(character) < 32 for character in candidate):
        raise HTTPException(status_code=400, detail="파일 이름에 사용할 수 없는 문자가 있습니다.")
    extension = Path(candidate).suffix.lower()
    if extension not in {".pdf", ".txt", ".md", ".py"}:
        raise HTTPException(status_code=400, detail="PDF, TXT, MD, PY 파일만 업로드할 수 있습니다.")
    safe_name = re.sub(r"[^0-9A-Za-z가-힣._() -]", "_", candidate).strip(" .")
    if not safe_name or Path(safe_name).suffix.lower() != extension:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    return safe_name


def ensure_within_directory(path: Path, directory: Path) -> Path:
    resolved_path = path.resolve()
    if resolved_path.parent != directory.resolve():
        raise HTTPException(status_code=400, detail="파일 저장 경로가 올바르지 않습니다.")
    return resolved_path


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
            CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'chat', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, role TEXT NOT NULL CHECK(role IN ('user', 'assistant')), content TEXT NOT NULL, sources_json TEXT, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, filename TEXT NOT NULL, stored_path TEXT NOT NULL, content_hash TEXT, chunk_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS mistakes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, topic TEXT NOT NULL, question TEXT NOT NULL, user_answer TEXT NOT NULL, correct_answer TEXT NOT NULL, explanation TEXT NOT NULL, created_at TEXT NOT NULL);
            """
        )
        try:
            connection.execute("ALTER TABLE messages ADD COLUMN sources_json TEXT")
        except sqlite3.OperationalError:
            # Existing databases already contain this column.
            pass
        try:
            connection.execute("ALTER TABLE documents ADD COLUMN content_hash TEXT")
        except sqlite3.OperationalError:
            # Existing databases already contain this column.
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
    connection.execute("INSERT INTO sessions(token, user_id, created_at) VALUES (?, ?, ?)", (token, user_id, utc_now()))
    return token


def get_current_user(authorization: str | None) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="로그인이 필요합니다.")
    token = authorization.removeprefix("Bearer ").strip()
    with connect_db() as connection:
        user = connection.execute("SELECT users.id, users.username FROM users JOIN sessions ON sessions.user_id = users.id WHERE sessions.token = ?", (token,)).fetchone()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="유효하지 않은 로그인입니다.")
    return user


def get_owned_chat(chat_id: int, user_id: int) -> sqlite3.Row:
    with connect_db() as connection:
        row = connection.execute("SELECT * FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
    return row


def message_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_sources = data.pop("sources_json", None)
    try:
        data["sources"] = json.loads(raw_sources) if raw_sources else []
    except json.JSONDecodeError:
        data["sources"] = []
    return data


def chat_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in ("id", "title", "kind", "created_at", "updated_at")}


def persist_chat_exchange(chat_id: int, content: str, assistant_content: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
    with connect_db() as connection:
        user_cursor = connection.execute("INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'user', ?, ?, ?)", (chat_id, content, "[]", utc_now()))
        assistant_cursor = connection.execute("INSERT INTO messages(chat_id, role, content, sources_json, created_at) VALUES (?, 'assistant', ?, ?, ?)", (chat_id, assistant_content, json.dumps(sources, ensure_ascii=False), utc_now()))
        connection.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (utc_now(), chat_id))
        chat = connection.execute("SELECT title FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if chat and chat["title"] == "새 채팅":
            connection.execute("UPDATE chats SET title = ? WHERE id = ?", (" ".join(content.strip().split())[:30] or "새 채팅", chat_id))
        user_row = connection.execute("SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?", (user_cursor.lastrowid,)).fetchone()
        assistant_row = connection.execute("SELECT id, role, content, sources_json, created_at FROM messages WHERE id = ?", (assistant_cursor.lastrowid,)).fetchone()
    return {"user_message": message_to_dict(user_row), "assistant_message": message_to_dict(assistant_row)}
