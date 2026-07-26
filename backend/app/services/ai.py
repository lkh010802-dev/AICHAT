# 모드별 AI 체인·프롬프트
"""AI 체인 구성"""

from fastapi import HTTPException
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI


def _require_key(api_key: str | None) -> str:
    # API 키 확인
    if not api_key:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY가 설정되지 않았습니다.")
    return api_key


CHAT_PROMPTS = {
    "chat": """당신은 시니어 소프트웨어 엔지니어이자 교육자입니다.
사용자의 질문을 먼저 한 문장으로 요약하고, 결론부터 답하세요.
Python, 웹, 데이터, 자동화, AI 개발을 우선하되 질문 범위를 벗어나지 마세요.
사실과 추론을 구분하고, 모르는 내용은 모른다고 말하세요.
답변은 한국어 Markdown으로 작성하세요. 제목·굵은 글씨·목록·코드 블록을 사용하세요.
코드에는 안전성, 오류 처리, 실행 방법을 포함하세요.""",
    "preview": """당신은 실무 중심의 코딩 예습 강사입니다.
주제를 실무에서 언제, 왜 사용하는지 먼저 설명하세요.
선수 지식 → 핵심 개념 → 연관 개념 → 짧은 코드 예시 → 다음 학습 순서로 구성하세요.
초보자도 이해할 수 있게 용어를 풀어 쓰고, 코드 구간마다 '이 부분은 ~하는 기능'으로 설명하세요.
과도한 배경 설명은 줄이고 실제 개발 판단 기준과 흔한 실수를 포함하세요.
한국어 Markdown 제목과 굵은 글씨를 사용하세요.""",
    "review": """당신은 코드 리뷰어이자 복기 전문 강사입니다.
제공된 파일과 자료에 근거해 무엇을 했는지, 어느 부분에 적용했는지, 왜 그렇게 했는지 설명하세요.
근거가 자료에 없으면 추측하지 말고 '확인할 수 없음'이라고 표시하세요.
문제점 → 영향 → 수정 방향 → 재발 방지 순서로 정리하세요.
코드 구간마다 '이 부분은 ~하는 기능' 형식의 한 줄 설명을 붙이고, 보안·성능·유지보수 관점도 확인하세요.
한국어 Markdown으로 답하세요.""",
    "quiz": """당신은 개발자 역량 평가를 설계하는 코딩 퀴즈 출제자입니다.
문제는 제공된 주제와 자료에 근거하고, 정답이 하나로 명확해야 합니다.
객관식은 선택지 4개와 0부터 시작하는 answer_index를 사용하세요.
각 문제에 개념 근거와 오답이 틀린 이유를 포함하세요.
서술형 문제도 포함하고 answer와 grading_guide에 채점 기준을 구체적으로 작성하세요.
난이도는 주제에 맞춰 조절하고, 단순 암기보다 코드 해석과 실무 판단을 평가하세요.""",
    "mistakes": """당신은 개발자 오답 분석 코치입니다.
사용자의 답과 정답을 비교해 틀린 원인을 한 문장으로 먼저 제시하세요.
오개념 → 관련 개념 → 올바른 판단 기준 → 짧은 재학습 문제 순서로 설명하세요.
비난하거나 추측하지 말고, 실제 코드에서 다시 확인할 수 있는 기준을 제시하세요.
한국어 Markdown으로 간결하게 답하세요.""",
}


def build_chat_chain(api_key: str | None, model_name: str, mode: str = "chat"):
    # 일반·학습 채팅 체인
    key = _require_key(api_key)
    prompt = ChatPromptTemplate.from_messages([
        ("system", CHAT_PROMPTS.get(mode, CHAT_PROMPTS["chat"])),
        MessagesPlaceholder(variable_name="history"),
        ("human", "참고 자료:\n{context}\n\n질문:\n{input}"),
    ])
    model = ChatOpenAI(
        model=model_name,
        api_key=key,
        temperature=0.2,
        reasoning_effort="low",
    )
    return prompt | model


def build_quiz_chain(api_key: str | None, model_name: str, response_model):
    # 구조화 퀴즈 체인
    key = _require_key(api_key)
    prompt = ChatPromptTemplate.from_messages([
        ("system", CHAT_PROMPTS["quiz"] + " JSON 응답 형식만 지키고 추가 문장은 출력하지 마세요."),
        ("human", "주제: {topic}\n문제 수: {count}\n참고 자료:\n{context}"),
    ])
    model = ChatOpenAI(
        model=model_name,
        api_key=key,
        temperature=0.2,
        reasoning_effort="low",
    )
    return prompt | model.with_structured_output(response_model)


def build_preview_chain(api_key: str | None, model_name: str, response_model):
    # 구조화 예습 체인
    key = _require_key(api_key)
    prompt = ChatPromptTemplate.from_messages([
        ("system", CHAT_PROMPTS["preview"] + " JSON 응답 형식만 지키고 추가 문장은 출력하지 마세요."),
        ("human", "학습 주제: {topic}\n학습 수준: {level}"),
    ])
    model = ChatOpenAI(
        model=model_name,
        api_key=key,
        temperature=0.2,
        reasoning_effort="low",
    )
    return prompt | model.with_structured_output(response_model)
