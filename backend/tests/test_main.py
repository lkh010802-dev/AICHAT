import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from app import main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Use an isolated SQLite database for every API test."""
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "study_helper.db")
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "CHROMA_DIR", tmp_path / "chroma")
    with TestClient(main.app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("(25 * 4) / 2 + 10", "60"),
        ("2 ** 3", "8"),
        ("7 // 2", "3"),
    ],
)
def test_calculator_valid_expressions(client, expression, expected):
    response = client.post("/tools/calculator", json={"expression": expression})

    assert response.status_code == 200
    assert response.json()["result"] == expected


@pytest.mark.parametrize("expression", ["2 ** 21", "__import__('os')", "1 / 0"])
def test_calculator_rejects_unsafe_or_invalid_expressions(client, expression):
    response = client.post("/tools/calculator", json={"expression": expression})

    assert response.status_code == 400


def test_signup_login_session_and_chat_access(client):
    credentials = {"username": "test_student", "password": "safe-password"}

    signup = client.post("/auth/signup", json=credentials)
    assert signup.status_code == 200
    token = signup.json()["token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == credentials["username"]

    create_chat = client.post(
        "/chats",
        json={"kind": "review"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create_chat.status_code == 200
    assert create_chat.json()["kind"] == "review"

    assert client.get("/chats").status_code == 401

    logout = client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout.status_code == 200
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_login_rejects_wrong_password(client):
    credentials = {"username": "login_student", "password": "safe-password"}
    assert client.post("/auth/signup", json=credentials).status_code == 200

    response = client.post(
        "/auth/login",
        json={"username": credentials["username"], "password": "wrong-password"},
    )

    assert response.status_code == 401


def test_guest_message_requires_non_empty_content_without_calling_ai(client):
    response = client.post("/guest/message", json={"content": ""})

    assert response.status_code == 422


def test_cors_origins_are_parsed_without_wildcard():
    assert main.parse_cors_origins("https://study.example, http://localhost:5173/") == [
        "https://study.example",
        "http://localhost:5173",
    ]
    assert main.parse_cors_origins("*") == []


def test_upload_filename_is_sanitized_and_validated(tmp_path):
    assert main.sanitize_upload_filename("../lesson.py") == "lesson.py"
    assert main.sanitize_upload_filename("수업 자료!.pdf") == "수업 자료_.pdf"

    with pytest.raises(HTTPException):
        main.sanitize_upload_filename("virus.exe")
    with pytest.raises(HTTPException):
        main.sanitize_upload_filename("a" * 121 + ".txt")

    safe_directory = tmp_path / "user" / "review"
    safe_directory.mkdir(parents=True)
    assert main.ensure_within_directory(safe_directory / "saved.txt", safe_directory).parent == safe_directory.resolve()
    with pytest.raises(HTTPException):
        main.ensure_within_directory(tmp_path / "outside.txt", safe_directory)


def test_calculator_error_does_not_expose_internal_exception(client):
    response = client.post("/tools/calculator", json={"expression": "1 / 0"})

    assert response.status_code == 400
    assert "ZeroDivisionError" not in response.json()["detail"]
