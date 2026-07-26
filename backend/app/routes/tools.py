# 계산기·웹 검색 라우트
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from openai import AsyncOpenAI

from ..schemas import CalculatorRequest, CalculatorResponse, WebSearchRequest, WebSearchResponse


def build_tools_router(api_key: str | None, model_name: str, calculate_expression: Callable[[str], str], extract_web_sources: Callable[[Any], list[dict[str, str]]]) -> APIRouter:
    # 도구 라우터 생성
    router = APIRouter(prefix="/tools")

    @router.post("/web-search", response_model=WebSearchResponse)
    async def web_search(payload: WebSearchRequest) -> WebSearchResponse:
        # 웹 검색
        if not api_key:
            raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
        try:
            response = await AsyncOpenAI(api_key=api_key).responses.create(model=model_name, tools=[{"type": "web_search"}], input="한국어로 답변하세요. 최신 자료를 참고해 핵심만 설명하고 출처를 남겨 주세요.\n\n질문: " + payload.query.strip())
        except Exception as error:
            raise HTTPException(status_code=502, detail="웹 검색 중 오류가 발생했습니다.") from error
        answer = (response.output_text or "").strip()
        if not answer:
            raise HTTPException(status_code=502, detail="웹 검색 결과가 비어 있습니다.")
        return WebSearchResponse(answer=answer, sources=extract_web_sources(response))

    @router.post("/calculator", response_model=CalculatorResponse)
    async def calculator(payload: CalculatorRequest) -> CalculatorResponse:
        # 수식 계산
        expression = payload.expression.strip()
        try:
            result = calculate_expression(expression)
        except (SyntaxError, ValueError, ZeroDivisionError, OverflowError) as error:
            raise HTTPException(status_code=400, detail="계산할 수 없는 수식입니다. 지원되는 연산자를 확인해 주세요.") from error
        return CalculatorResponse(expression=expression, result=result)

    return router
