# 예습·퀴즈 라우트
from collections.abc import Callable
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from ..schemas import PreviewRequest, PreviewResponse, QuizRequest, QuizResponse

logger = logging.getLogger(__name__)


def build_study_router(build_quiz_chain: Callable[[], Any], build_preview_chain: Callable[[], Any], normalize_quiz_response: Callable[[Any], QuizResponse], normalize_preview_response: Callable[[Any], PreviewResponse], cache_key: Callable[..., str], quiz_cache: Any, preview_cache: Any, get_current_user: Callable[[str | None], Any], get_review_chat: Callable[[int, int], Any], retrieve_review_context: Callable[[int, int, str], tuple[str, list[dict[str, Any]]]]) -> APIRouter:
    # 학습 라우터 생성
    router = APIRouter()

    @router.post("/tools/quiz", response_model=QuizResponse)
    async def generate_quiz(payload: QuizRequest) -> QuizResponse:
        # 일반 퀴즈
        key = cache_key("quiz", payload.topic.strip().casefold(), str(payload.count), payload.context.strip())
        cached = quiz_cache.get(key)
        if cached is not None:
            return cached
        try:
            result = await build_quiz_chain().ainvoke({"topic": payload.topic, "count": payload.count, "context": payload.context or "(참고 자료 없음)"})
            response = normalize_quiz_response(result)
            quiz_cache.set(key, response)
            return response
        except HTTPException:
            raise
        except (ValueError, TypeError) as error:
            logger.exception("quiz response validation failed")
            raise HTTPException(status_code=502, detail="퀴즈 응답 형식이 올바르지 않습니다.") from error
        except Exception as error:
            logger.exception("quiz generation failed")
            raise HTTPException(status_code=502, detail="퀴즈를 만드는 중 문제가 발생했습니다.") from error

    @router.post("/chats/{chat_id}/quiz", response_model=QuizResponse)
    async def generate_review_quiz(chat_id: int, payload: QuizRequest, authorization: str | None = Header(default=None)) -> QuizResponse:
        # 자료 기반 퀴즈
        user = get_current_user(authorization)
        get_review_chat(chat_id, user["id"])
        context, _ = retrieve_review_context(user["id"], chat_id, payload.topic.strip())
        key = cache_key("review-quiz", str(chat_id), payload.topic.strip().casefold(), str(payload.count), context)
        cached = quiz_cache.get(key)
        if cached is not None:
            return cached
        try:
            result = await build_quiz_chain().ainvoke({"topic": payload.topic, "count": payload.count, "context": context or payload.context or "(참고 자료 없음)"})
            response = normalize_quiz_response(result)
            quiz_cache.set(key, response)
            return response
        except HTTPException:
            raise
        except (ValueError, TypeError) as error:
            logger.exception("review quiz response validation failed: chat_id=%s", chat_id)
            raise HTTPException(status_code=502, detail="자료 기반 퀴즈 응답 형식이 올바르지 않습니다.") from error
        except Exception as error:
            logger.exception("review quiz generation failed: chat_id=%s", chat_id)
            raise HTTPException(status_code=502, detail="자료 기반 퀴즈를 만드는 중 문제가 발생했습니다.") from error

    @router.post("/tools/preview", response_model=PreviewResponse)
    async def generate_preview(payload: PreviewRequest) -> PreviewResponse:
        # 예습 생성
        key = cache_key("preview", payload.topic.strip().casefold(), payload.level.strip().casefold())
        cached = preview_cache.get(key)
        if cached is not None:
            return cached
        try:
            result = await build_preview_chain().ainvoke({"topic": payload.topic, "level": payload.level})
            response = normalize_preview_response(result)
            preview_cache.set(key, response)
            return response
        except (ValueError, TypeError) as error:
            logger.exception("preview response validation failed")
            raise HTTPException(status_code=502, detail="예습 응답 형식이 올바르지 않습니다.") from error
        except Exception as error:
            logger.exception("preview generation failed")
            raise HTTPException(status_code=502, detail="예습 내용을 만드는 중 문제가 발생했습니다.") from error

    return router
