# 백엔드·프론트엔드 동시 실행
param(
    [int]$BackendPort = 8001,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"

# PATH 복제
# 자식 프로세스용 환경 변수
$processPath = $env:Path
[Environment]::SetEnvironmentVariable("PATH", $null, "Process")
[Environment]::SetEnvironmentVariable("Path", $processPath, "Process")

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendRoot = Join-Path $projectRoot "backend"
$frontendRoot = Join-Path $projectRoot "frontend"
$backendPython = Join-Path $backendRoot ".venv\Scripts\python.exe"
$viteEntry = Join-Path $frontendRoot "node_modules\vite\bin\vite.js"

function Find-Executable {
    param([string]$Name, [string]$Fallback)

    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }
    if ($Fallback -and (Test-Path $Fallback)) {
        return $Fallback
    }
    return $null
}

if (-not (Test-Path $backendPython)) {
    $bundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    $basePython = Find-Executable "python" $bundledPython
    if (-not $basePython) {
        throw "Python 3 was not found. Install Python and run this script again."
    }

    Write-Host "[setup] Creating the backend virtual environment..."
    & $basePython -m venv (Join-Path $backendRoot ".venv")
}

& $backendPython -c "import fastapi, uvicorn" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[setup] Installing backend packages..."
    & $backendPython -m ensurepip --upgrade
    & $backendPython -m pip install -r (Join-Path $backendRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install backend packages."
    }
}

$bundledNode = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
$node = Find-Executable "node" $bundledNode
if (-not $node) {
    throw "Node.js was not found. Install Node.js and run this script again."
}
if (-not (Test-Path $viteEntry)) {
    throw "Frontend packages are missing. Run npm install in the frontend directory first."
}

$env:VITE_API_BASE_URL = "http://localhost:$BackendPort"
$env:CORS_ORIGINS = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort"

$backendProcess = $null
$frontendProcess = $null

try {
    Write-Host "[start] backend  http://localhost:$BackendPort"
    # app 폴더만 감시
    $backendProcess = Start-Process -FilePath $backendPython `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--reload", "--reload-dir", "app") `
        -WorkingDirectory $backendRoot -NoNewWindow -PassThru

    Write-Host "[start] frontend http://localhost:$FrontendPort"
    $frontendProcess = Start-Process -FilePath $node `
        -ArgumentList @($viteEntry, "--host", "127.0.0.1", "--port", "$FrontendPort") `
        -WorkingDirectory $frontendRoot -NoNewWindow -PassThru

    $healthUrl = "http://127.0.0.1:$BackendPort/health"
    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        try {
            $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
            if ($health.status -eq "ok") { $ready = $true; break }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw "Backend health check failed: $healthUrl" }
    $frontendUrl = "http://127.0.0.1:$FrontendPort"
    $frontendReady = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        try {
            Invoke-WebRequest -Uri $frontendUrl -TimeoutSec 2 | Out-Null
            $frontendReady = $true
            break
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    if (-not $frontendReady) { throw "Frontend health check failed: $frontendUrl" }
    Start-Process "http://127.0.0.1:$FrontendPort"
    Write-Host "[ready] Both servers are running. Press Ctrl+C to stop them."

    while (-not $backendProcess.HasExited -and -not $frontendProcess.HasExited) {
        Start-Sleep -Milliseconds 500
        $backendProcess.Refresh()
        $frontendProcess.Refresh()
    }

    if ($backendProcess.HasExited) {
        throw "Backend stopped (exit code: $($backendProcess.ExitCode))."
    }
    throw "Frontend stopped (exit code: $($frontendProcess.ExitCode))."
}
finally {
    foreach ($process in @($frontendProcess, $backendProcess)) {
        if ($process -and -not $process.HasExited) {
            & taskkill.exe /PID $process.Id /T /F 2>$null | Out-Null
        }
    }
    Write-Host "[stop] Backend and frontend stopped."
}
