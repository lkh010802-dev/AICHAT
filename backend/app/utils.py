# 파일·경로·계산 공통 함수
"""공통 보조 함수"""

import ast
import math
import operator
import re
from pathlib import Path

from fastapi import HTTPException


ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md", ".py"}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_FILENAME_LENGTH = 120


def sanitize_upload_filename(filename: str | None) -> str:
    # 업로드 파일명 정리
    candidate = Path((filename or "").replace("\\", "/")).name
    if not candidate or candidate in {".", ".."}:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    if len(candidate) > MAX_FILENAME_LENGTH:
        raise HTTPException(status_code=400, detail="파일 이름은 120자 이하로 입력해 주세요.")
    if any(ord(character) < 32 for character in candidate):
        raise HTTPException(status_code=400, detail="파일 이름에 사용할 수 없는 문자가 있습니다.")
    extension = Path(candidate).suffix.lower()
    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise HTTPException(status_code=400, detail="PDF, TXT, MD, PY 파일만 업로드할 수 있습니다.")
    safe_name = re.sub(r"[^0-9A-Za-z가-힣._() -]", "_", candidate).strip(" .")
    if not safe_name or safe_name in {".", ".."} or Path(safe_name).suffix.lower() != extension:
        raise HTTPException(status_code=400, detail="파일 이름을 확인해 주세요.")
    return safe_name


def ensure_within_directory(path: Path, directory: Path) -> Path:
    # 저장 경로 검사
    resolved_path = path.resolve()
    resolved_directory = directory.resolve()
    if resolved_path.parent != resolved_directory:
        raise HTTPException(status_code=400, detail="파일 저장 경로가 올바르지 않습니다.")
    return resolved_path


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
    # 수식 AST 검사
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
    # 수식 계산
    tree = ast.parse(expression.strip(), mode="eval")
    value = evaluate_calculator_node(tree.body)
    if not math.isfinite(float(value)):
        raise ValueError("계산 결과가 너무 크거나 유효하지 않습니다.")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f"{value:.12g}"
