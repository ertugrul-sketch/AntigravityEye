@echo off
chcp 65001 >nul
setlocal

:: Auto-elevate to Administrator (UAC) if not already elevated
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [AntigravityEye] Requesting Administrator privileges...
    if "%~1"=="" (
        powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)

cd /d "%~dp0"

echo ==================================================
echo   AntigravityEye - Local Observability Dashboard
echo   Running as Administrator on http://127.0.0.1:8765
echo ==================================================

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 backend\server.py %*
    goto :end
)

where python >nul 2>&1
if %errorlevel%==0 (
    python backend\server.py %*
    goto :end
)

echo [ERROR] Python 3.9+ not found in PATH. Please install Python 3.9+.
pause

:end
endlocal
