@echo off
echo ========================================
echo PREREQUISITE CHECKER
echo ========================================
echo.

set ERRORS=0

REM Check Docker
echo [1/10] Checking Docker...
docker --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   ❌ MISSING - Install Docker Desktop
    set /a ERRORS+=1
) else (
    docker info >nul 2>&1
    if %errorlevel% neq 0 (
        echo   ⚠️  INSTALLED but NOT RUNNING - Start Docker Desktop
        set /a ERRORS+=1
    ) else (
        echo   ✅ OK
    )
)

REM Check Python
echo [2/10] Checking Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   ❌ MISSING - Install Python 3.8+
    set /a ERRORS+=1
) else (
    echo   ✅ OK
)

REM Check Node.js
echo [3/10] Checking Node.js...
node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   ❌ MISSING - Install Node.js 16+
    set /a ERRORS+=1
) else (
    echo   ✅ OK
)

REM Check Ollama
echo [4/10] Checking Ollama...
ollama --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   ❌ MISSING - Install Ollama
    set /a ERRORS+=1
) else (
    echo   ✅ OK
)

REM Check Database
echo [5/10] Checking Database...
if exist interview_slots.db (
    echo   ✅ OK
) else (
    echo   ⚠️  MISSING - Run: python init_database.py
    set /a ERRORS+=1
)

REM Check LiveKit Config
echo [6/10] Checking LiveKit Config...
if exist livekit-local\livekit.yaml (
    echo   ✅ OK
) else (
    echo   ❌ MISSING - livekit.yaml not found
    set /a ERRORS+=1
)

REM Check Python Agent
echo [7/10] Checking Python Agent...
if exist livekit-python-agent\test_connect.py (
    echo   ✅ OK
) else (
    echo   ❌ MISSING - test_connect.py not found
    set /a ERRORS+=1
)

REM Check STT Module
echo [8/10] Checking STT Module...
if exist livekit-python-agent\stt_sarvam.py (
    echo   ✅ OK
) else (
    echo   ❌ MISSING - stt_sarvam.py not found
    set /a ERRORS+=1
)

REM Check TTS Module
echo [9/10] Checking TTS Module...
if exist livekit-python-agent\tts_sarvam.py (
    echo   ✅ OK
) else (
    echo   ❌ MISSING - tts_sarvam.py not found
    set /a ERRORS+=1
)

REM Check Frontend
echo [10/10] Checking Frontend...
if exist livekit-client\meet\package.json (
    if exist livekit-client\meet\node_modules (
        echo   ✅ OK
    ) else (
        echo   ⚠️  package.json found but node_modules missing
        echo       Run: cd livekit-client\meet ^&^& npm install
        set /a ERRORS+=1
    )
) else (
    echo   ❌ MISSING - Frontend not found
    set /a ERRORS+=1
)

echo.
echo ========================================
if %ERRORS% equ 0 (
    echo ✅ ALL CHECKS PASSED!
    echo You can now run START_ALL_SERVICES.bat
) else (
    echo ❌ FOUND %ERRORS% ISSUE(S)
    echo Please fix the issues above before starting
)
echo ========================================
echo.
pause
