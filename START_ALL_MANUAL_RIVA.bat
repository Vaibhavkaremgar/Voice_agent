@echo off
REM ========================================
REM AI Interview System - Alternative Version
REM Opens Ubuntu in separate Windows Terminal
REM ========================================

echo ========================================
echo AI INTERVIEW SYSTEM STARTUP
echo ========================================
echo.

REM Check if Docker Desktop is running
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
REM 1. START LIVEKIT SERVER
REM ==========================================
echo [1/5] Starting LiveKit Server...
cd C:\Users\ADMIN\Hr_project_root\livekit-local
start "LiveKit Server" cmd /k "docker run --rm --name livekit -p 7880:7880 -p 7881:7881 -p 7882:7882/udp -v %cd%\livekit.yaml:/livekit.yaml livekit/livekit-server --config /livekit.yaml --bind 0.0.0.0"
cd C:\Users\ADMIN\Hr_project_root
timeout /t 3 /nobreak >nul
echo [OK] LiveKit started
echo.

REM ==========================================
REM 2. START RIVA IN UBUNTU
REM ==========================================
echo [2/5] Starting Riva in Ubuntu...
echo.
echo ⚠️  MANUAL STEP: Ubuntu terminal will open
echo     Run this command in Ubuntu:
echo     cd /mnt/c/Users/ADMIN/riva/riva_quickstart_2.19.0/_
echo     bash riva_start.sh
echo.
echo Press any key to open Ubuntu terminal...
pause >nul

REM Open Ubuntu terminal - it will stay at the correct location
wt.exe -p Ubuntu

timeout /t 5 /nobreak >nul
echo [OK] Ubuntu terminal opened - Please run Riva commands manually
echo.

REM Wait for services
echo Waiting for services to initialize (20 seconds)...
echo (Make sure you start Riva in Ubuntu terminal)
timeout /t 20 /nobreak >nul

REM ==========================================
REM 3. START SLOT BOOKING APP
REM ==========================================
echo [3/5] Starting Slot Booking App...
cd C:\Users\ADMIN\Hr_project_root
start "Slot Booking App" cmd /k "venv\Scripts\activate && python slot_booking_app.py"
timeout /t 3 /nobreak >nul
echo [OK] Booking App started (port 5000)
echo.

REM ==========================================
REM 4. START BOT MANAGER
REM ==========================================
echo [4/5] Starting Bot Manager...
cd C:\Users\ADMIN\Hr_project_root
start "Bot Manager" cmd /k "venv\Scripts\activate && python bot_manager.py"
timeout /t 3 /nobreak >nul
echo [OK] Bot Manager started (port 5001)
echo.

REM ==========================================
REM 5. START LIVEKIT CLIENT
REM ==========================================
echo [5/5] Starting LiveKit Client...
cd C:\Users\ADMIN\Hr_project_root\livekit-client\meet
start "LiveKit Client" cmd /k "npm run dev"
cd C:\Users\ADMIN\Hr_project_root
timeout /t 3 /nobreak >nul
echo [OK] LiveKit Client started
echo.

REM ==========================================
REM COMPLETE
REM ==========================================
echo ========================================
echo ✅ STARTUP COMPLETE!
echo ========================================
echo.
echo Services:
echo   ✅ LiveKit      - http://localhost:7880
echo   ✅ Riva         - Manual (Ubuntu terminal)
echo   ✅ Booking      - http://localhost:5000
echo   ✅ Bot Manager  - http://localhost:5001
echo   ✅ Client       - http://localhost:3000
echo.
echo REMINDER: Run Riva in Ubuntu terminal:
echo   cd /mnt/c/Users/ADMIN/riva/riva_quickstart_2.19.0/_
echo   bash riva_start.sh
echo.
echo ========================================
pause
