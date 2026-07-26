# AICHAT

## backend + frontend 동시 실행

Windows에서 프로젝트 루트의 `start.cmd`를 더블 클릭하거나 터미널에서 다음 명령을 실행합니다.

```powershell
.\start.ps1
```

- frontend: <http://localhost:5173>
- backend API: <http://localhost:8001>
- API 문서: <http://localhost:8001/docs>

처음 실행할 때 backend 가상환경이 없으면 자동으로 만들고 Python 패키지를 설치합니다. 종료할 때는 실행 중인 터미널에서 `Ctrl+C`를 누릅니다.

AI 기능을 사용하려면 `backend/.env` 파일에 아래 값을 설정합니다.

```dotenv
OPENAI_API_KEY=your-api-key
```
