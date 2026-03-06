@echo off
REM ========================================
REM AI Interview System - SARVAM VERSION
REM CPU Only - Ollama + LLaMA
REM Uses Python Virtual Environment (venv)
REM ========================================

echo ========================================
echo AI INTERVIEW SYSTEM STARTUP (SARVAM)
echo ========================================
echo.

REM ==========================================
REM PROJECT ROOT
REM ==========================================
set PROJECT_ROOT=%~dp0
cd /d %PROJECT_ROOT%

REM ==========================================
REM PYTHON VENV PATH
REM ==========================================
set VENV_PYTHON=%PROJECT_ROOT%venv\Scripts\python.exe

if not exist "%VENV_PYTHON%" (
    echo [ERROR] Virtual environment not found!
    echo Expected: %VENV_PYTHON%
    echo Please create venv using:
    echo     python -m venv venv
    pause
    exit /b 1
)

echo [OK] Virtual environment detected
echo.

REM ==========================================
REM CHECK DOCKER
REM ==========================================
docker info >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Docker Desktop is not running!
    echo Please start Docker Desktop manually and try again.
    pause
    exit /b 1
)

echo [OK] Docker Desktop is running
echo.

REM ==========================================
REM 1. START LIVEKIT STACK (LiveKit + Redis + Egress)
REM ==========================================
echo [1/4] Starting LiveKit stack (LiveKit + Redis + Egress)...

REM Clean up legacy containers if present to avoid port/name conflicts
docker rm -f livekit >nul 2>&1
docker rm -f redis >nul 2>&1

cd livekit-local
docker-compose -f docker-compose-egress.yml up -d
if %errorlevel% neq 0 (
    echo [ERROR] Failed to start LiveKit docker stack
    cd ..
    pause
    exit /b 1
)
cd ..

timeout /t 5 /nobreak >nul
echo [OK] LiveKit stack started (recordings enabled)
echo.

REM ==========================================
REM 4. START SLOT BOOKING APP (FLASK)
REM ==========================================
echo [2/4] Starting Slot Booking App...

start "Slot Booking App" cmd /k ^
"%VENV_PYTHON% slot_booking_app.py"

timeout /t 3 /nobreak >nul
echo [OK] Slot Booking App started (port 5000)
echo.

REM ==========================================
REM 5. START BOT MANAGER (FLASK + OLLAMA)
REM ==========================================
echo [3/4] Starting Bot Manager...

start "Bot Manager" cmd /k ^
"%VENV_PYTHON% bot_manager.py"

timeout /t 3 /nobreak >nul
echo [OK] Bot Manager started (port 5001)
echo.

REM ==========================================
REM 6. START LIVEKIT CLIENT (FRONTEND)
REM ==========================================
echo [4/4] Starting LiveKit Client...

cd livekit-client\meet

start "LiveKit Client" cmd /k "npm run dev"

cd ..\..
timeout /t 3 /nobreak >nul
echo [OK] LiveKit Client started
echo.

REM ==========================================
REM STARTUP COMPLETE
REM ==========================================
echo ========================================
echo ✅ ALL SERVICES STARTED SUCCESSFULLY!
echo ========================================
echo.
echo Running Services:
echo   ✅ Redis             - Port 6379 (Docker)
echo   ✅ LiveKit Server    - Port 7880 (Docker)
echo   ✅ LiveKit Egress    - Recording Service (Docker)
echo   ✅ Slot Booking App  - Port 5000 (Flask)
echo   ✅ Bot Manager       - Port 5001 (Flask)
echo   ✅ LiveKit Client    - Port 3000 (npm dev)
echo   ✅ Ollama LLM        - Local (phi3:mini)
echo.
echo 📹 Recordings saved to: recordings/
echo.
echo ========================================
echo NEXT STEPS:
echo ========================================
echo.
echo 1. Wait 10 seconds for services to initialize
echo.
echo 2. Open booking page:
echo    http://localhost:5000/?email=test@test.com^&name=John^&resume=Python%20dev^&jd=Senior%20dev
echo.
echo 3. Select a slot and book it
echo.
echo 4. Join meeting link
echo.
echo 5. Bot will auto-join via Bot Manager
echo.
echo ========================================
echo TO STOP SERVICES:
echo ========================================
echo.
echo Close all opened command windows
echo OR run:
echo cd livekit-local ^&^& docker-compose -f docker-compose-egress.yml down
echo.
echo ========================================
pause
