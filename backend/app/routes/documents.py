# 자료·코드 라우트
from collections.abc import Callable
import logging
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from ..schemas import CodeSearchRequest

logger = logging.getLogger(__name__)


def build_documents_router(connect_db: Callable[[], sqlite3.Connection], get_current_user: Callable[[str | None], sqlite3.Row], get_review_chat: Callable[[int, int], sqlite3.Row], get_vector_store: Callable[[int, int], Any], search_code_documents: Callable[[int, int, str], list[dict[str, Any]]]) -> APIRouter:
    # 자료 라우터 생성
    router = APIRouter()

    @router.get("/chats/{chat_id}/documents")
    async def list_documents(chat_id: int, authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        # 채팅 자료 목록
        user = get_current_user(authorization)
        get_review_chat(chat_id, user["id"])
        with connect_db() as connection:
            rows = connection.execute("SELECT id, filename, chunk_count, created_at FROM documents WHERE user_id = ? AND chat_id = ? ORDER BY id DESC", (user["id"], chat_id)).fetchall()
        return [dict(row) for row in rows]

    @router.get("/documents")
    async def list_all_documents(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        # 전체 자료 목록
        user = get_current_user(authorization)
        with connect_db() as connection:
            rows = connection.execute("SELECT documents.id, documents.chat_id, documents.filename, documents.chunk_count, documents.created_at, chats.title AS chat_title FROM documents JOIN chats ON chats.id = documents.chat_id WHERE documents.user_id = ? ORDER BY documents.id DESC", (user["id"],)).fetchall()
        return [dict(row) for row in rows]

    @router.delete("/documents/{document_id}")
    async def delete_document(document_id: int, authorization: str | None = Header(default=None)) -> dict[str, bool]:
        # 자료·파일·벡터 삭제
        user = get_current_user(authorization)
        with connect_db() as connection:
            document = connection.execute("SELECT id, chat_id, filename, stored_path FROM documents WHERE id = ? AND user_id = ?", (document_id, user["id"])).fetchone()
            if document is None:
                raise HTTPException(status_code=404, detail="자료를 찾을 수 없습니다.")
            connection.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (document_id, user["id"]))
        try:
            get_vector_store(user["id"], document["chat_id"]).delete(where={"filename": document["filename"]})
        except Exception:
            logger.exception("document vector delete failed: document_id=%s", document_id)
        Path(document["stored_path"]).unlink(missing_ok=True)
        return {"ok": True}

    @router.post("/chats/{chat_id}/code-search")
    async def code_search(chat_id: int, payload: CodeSearchRequest, authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        # 코드 검색
        user = get_current_user(authorization)
        get_review_chat(chat_id, user["id"])
        return search_code_documents(user["id"], chat_id, payload.query.strip())

    return router
