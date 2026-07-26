# 채팅 라우트
from collections.abc import Callable
import sqlite3
from typing import Any

from fastapi import APIRouter, Header

from ..schemas import ChatCreate, ChatRename


def build_chat_router(connect_db: Callable[[], sqlite3.Connection], get_current_user: Callable[[str | None], sqlite3.Row], get_owned_chat: Callable[[int, int], sqlite3.Row], chat_to_dict: Callable[[sqlite3.Row], dict[str, Any]], utc_now: Callable[[], str]) -> APIRouter:
    # 채팅 라우터 생성
    router = APIRouter()

    @router.get("/chats")
    async def list_chats(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        # 채팅 목록
        user = get_current_user(authorization)
        with connect_db() as connection:
            rows = connection.execute("SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (user["id"],)).fetchall()
        return [chat_to_dict(row) for row in rows]

    @router.post("/chats")
    async def create_chat(payload: ChatCreate, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        # 채팅 생성
        user = get_current_user(authorization)
        now = utc_now()
        with connect_db() as connection:
            cursor = connection.execute("INSERT INTO chats(user_id, title, kind, created_at, updated_at) VALUES (?, ?, ?, ?, ?)", (user["id"], payload.title or "새 채팅", payload.kind, now, now))
            row = connection.execute("SELECT * FROM chats WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return chat_to_dict(row)

    @router.patch("/chats/{chat_id}")
    async def rename_chat(chat_id: int, payload: ChatRename, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        # 채팅 이름 변경
        user = get_current_user(authorization)
        get_owned_chat(chat_id, user["id"])
        with connect_db() as connection:
            connection.execute("UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?", (payload.title.strip(), utc_now(), chat_id, user["id"]))
            row = connection.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return chat_to_dict(row)

    @router.delete("/chats/{chat_id}")
    async def delete_chat(chat_id: int, authorization: str | None = Header(default=None)) -> dict[str, bool]:
        # 채팅 삭제
        user = get_current_user(authorization)
        get_owned_chat(chat_id, user["id"])
        with connect_db() as connection:
            connection.execute("DELETE FROM chats WHERE id = ? AND user_id = ?", (chat_id, user["id"]))
        return {"ok": True}

    return router
