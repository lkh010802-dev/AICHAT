# 인증 라우트
from collections.abc import Callable
import sqlite3
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from ..schemas import Credentials


def build_auth_router(
    connect_db: Callable[[], sqlite3.Connection],
    hash_password: Callable[[str], str],
    verify_password: Callable[[str, str], bool],
    create_session: Callable[[sqlite3.Connection, int], str],
    get_current_user: Callable[[str | None], sqlite3.Row],
    utc_now: Callable[[], str],
) -> APIRouter:
    # 인증 라우터 생성
    router = APIRouter(prefix="/auth")

    @router.post("/signup")
    async def signup(payload: Credentials) -> dict[str, Any]:
        # 회원가입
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

    @router.post("/login")
    async def login(payload: Credentials) -> dict[str, Any]:
        # 로그인
        with connect_db() as connection:
            user = connection.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ?",
                (payload.username,),
            ).fetchone()
            if user is None or not verify_password(payload.password, user["password_hash"]):
                raise HTTPException(status_code=401, detail="사용자명 또는 비밀번호가 올바르지 않습니다.")
            token = create_session(connection, user["id"])
        return {"token": token, "user": {"id": user["id"], "username": user["username"]}}

    @router.get("/me")
    async def me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        # 로그인 확인
        user = get_current_user(authorization)
        return {"id": user["id"], "username": user["username"]}

    @router.post("/logout")
    async def logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
        # 로그아웃
        if authorization and authorization.startswith("Bearer "):
            token = authorization.removeprefix("Bearer ").strip()
            with connect_db() as connection:
                connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
        return {"ok": True}

    return router
