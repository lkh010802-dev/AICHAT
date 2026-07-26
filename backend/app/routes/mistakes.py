# 오답노트 라우트
from collections.abc import Callable
import sqlite3
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from ..schemas import MistakeCreate


def build_mistakes_router(connect_db: Callable[[], sqlite3.Connection], get_current_user: Callable[[str | None], sqlite3.Row], utc_now: Callable[[], str]) -> APIRouter:
    # 오답 라우터 생성
    router = APIRouter()

    @router.get("/mistakes")
    async def list_mistakes(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        # 오답 목록
        user = get_current_user(authorization)
        with connect_db() as connection:
            rows = connection.execute("SELECT id, topic, question, user_answer, correct_answer, explanation, created_at FROM mistakes WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
        return [dict(row) for row in rows]

    @router.post("/mistakes")
    async def create_mistake(payload: MistakeCreate, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        # 오답 저장
        user = get_current_user(authorization)
        with connect_db() as connection:
            cursor = connection.execute("INSERT INTO mistakes(user_id, topic, question, user_answer, correct_answer, explanation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (user["id"], payload.topic.strip(), payload.question.strip(), payload.user_answer.strip(), payload.correct_answer.strip(), payload.explanation.strip(), utc_now()))
            row = connection.execute("SELECT id, topic, question, user_answer, correct_answer, explanation, created_at FROM mistakes WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)

    @router.delete("/mistakes/{mistake_id}")
    async def delete_mistake(mistake_id: int, authorization: str | None = Header(default=None)) -> dict[str, bool]:
        # 오답 삭제
        user = get_current_user(authorization)
        with connect_db() as connection:
            row = connection.execute("SELECT id FROM mistakes WHERE id = ? AND user_id = ?", (mistake_id, user["id"])).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="오답노트를 찾을 수 없습니다.")
            connection.execute("DELETE FROM mistakes WHERE id = ? AND user_id = ?", (mistake_id, user["id"]))
        return {"ok": True}

    return router
