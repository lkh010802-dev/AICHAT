$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $projectRoot "backend"
$frontendDir = Join-Path $projectRoot "frontend"
$pythonPath = Join-Path $backendDir ".venv\Scripts\python.exe"
$backendLog = Join-Path $backendDir "backend-run-current.log"
$backendErrorLog = Join-Path $backendDir "backend-run-current-error.log"
$frontendLog = Join-Path $frontendDir "frontend-run-current.log"
$frontendErrorLog = Join-Path $frontendDir "frontend-run-current-error.log"

function Test-ListeningPort([int]$port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "백엔드 Python 실행 파일을 찾을 수 없습니다: $pythonPath"
}

$npmPath = (Get-Command npm.cmd -ErrorAction Stop).Source

if (-not (Test-ListeningPort 8001)) {
    Start-Process -FilePath $pythonPath `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8001") `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput $backendLog `
        -RedirectStandardError $backendErrorLog `
        -WindowStyle Hidden
    Write-Host "백엔드 시작: http://127.0.0.1:8001"
} else {
    Write-Host "백엔드가 이미 실행 중입니다: http://127.0.0.1:8001"
}

if (-not (Test-ListeningPort 5173)) {
    Start-Process -FilePath $npmPath `
        -ArgumentList @("run", "dev", "--", "--host", "0.0.0.0", "--port", "5173") `
        -WorkingDirectory $frontendDir `
        -RedirectStandardOutput $frontendLog `
        -RedirectStandardError $frontendErrorLog `
        -WindowStyle Hidden
    Write-Host "프런트엔드 시작: http://127.0.0.1:5173"
} else {
    Write-Host "프런트엔드가 이미 실행 중입니다: http://127.0.0.1:5173"
}

Start-Sleep -Seconds 3

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8001/health" -TimeoutSec 5
    if ($health.status -ne "ok") { throw "health 응답이 정상 상태가 아닙니다." }
    Write-Host "백엔드 health 확인 완료"
} catch {
    Write-Warning "백엔드 health 확인 실패: $($_.Exception.Message)"
}

try {
    $frontend = Invoke-WebRequest -Uri "http://127.0.0.1:5173/" -UseBasicParsing -TimeoutSec 5
    if ($frontend.StatusCode -ne 200) { throw "프런트엔드 응답 코드: $($frontend.StatusCode)" }
    Write-Host "프런트엔드 응답 확인 완료"
} catch {
    Write-Warning "프런트엔드 응답 확인 실패: $($_.Exception.Message)"
}

Start-Process "http://127.0.0.1:5173/"
Write-Host "기본 브라우저를 열었습니다."

Write-Host ""
Write-Host "실행 완료: http://127.0.0.1:5173"
