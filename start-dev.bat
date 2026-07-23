@echo off
setlocal
cd /d "%~dp0"

rem Use the full Windows PowerShell path so this works from Explorer and cmd.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-dev.ps1"
if errorlevel 1 (
  echo Startup failed. Check the terminal output and log files.
  pause
  exit /b 1
)

echo.
echo Study Helper is ready: http://127.0.0.1:5173
pause
