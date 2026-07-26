# AI 응답 정리
"""예습·퀴즈 응답 검증"""

from ..schemas import PreviewResponse, QuizQuestion, QuizResponse


def normalize_preview_response(result: PreviewResponse) -> PreviewResponse:
    # 예습 항목 수 정리
    return PreviewResponse(
        title=result.title,
        overview=result.overview,
        prerequisites=(result.prerequisites or ["기초 개념 확인"])[:8],
        key_points=(result.key_points or ["핵심 개념을 정리해 보세요."])[:8],
        study_plan=(result.study_plan or ["예습 내용을 순서대로 복습하세요."])[:8],
    )


def normalize_quiz_response(result: QuizResponse) -> QuizResponse:
    # 퀴즈 항목 수 정리
    questions: list[QuizQuestion] = []
    for question in result.questions:
        options = list(question.options[:4])
        if len(options) < 4:
            raise ValueError("퀴즈 선택지가 4개보다 적습니다.")
        questions.append(QuizQuestion(question=question.question, options=options, answer_index=min(max(int(question.answer_index), 0), 3), explanation=question.explanation))
    if not questions:
        raise ValueError("퀴즈 문제가 비어 있습니다.")
    return QuizResponse(title=result.title, questions=questions, subjective_questions=result.subjective_questions or [])
