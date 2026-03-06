@echo off
REM ========================================
REM AI Interview System - Stop All Services
REM ========================================

echo ========================================
echo STOPPING ALL SERVICES
echo ========================================
echo.

REM Stop LiveKit Docker container
echo [1/7] Stopping LiveKit Server...
docker stop livekit 2>nul
if %errorlevel% equ 0 (
    echo [OK] LiveKit stopped
) else (
    echo [INFO] LiveKit was not running
)
echo.

REM Stop Redis
echo [2/7] Stopping Redis...
docker stop redis 2>nul
if %errorlevel% equ 0 (
    echo [OK] Redis stopped
) else (
    echo [INFO] Redis was not running
)
echo.

REM Stop LiveKit Egress
echo [3/7] Stopping LiveKit Egress (Recording)...
cd livekit-local
docker-compose -f docker-compose-egress.yml down 2>nul
cd ..
echo [OK] LiveKit Egress stopped
echo.

REM Stop Riva in Ubuntu/WSL
echo [4/7] Stopping Riva Services...
wsl -u tempuser bash -c "cd /mnt/c/Users/ADMIN/riva/riva_quickstart_2.19.0/_ && bash riva_stop.sh" 2>nul
if %errorlevel% equ 0 (
    echo [OK] Riva stopped
) else (
    echo [INFO] Could not stop Riva (may not be running)
)
echo.

REM Kill Python processes (slot_booking_app.py and bot_manager.py)
echo [5/7] Stopping Python services...
taskkill /FI "WINDOWTITLE eq Slot Booking App*" /F 2>nul
taskkill /FI "WINDOWTITLE eq Bot Manager*" /F 2>nul
echo [OK] Python services stopped
echo.

REM Kill LiveKit Client (npm dev)
echo [6/7] Stopping LiveKit Client...
taskkill /FI "WINDOWTITLE eq LiveKit Client*" /F 2>nul
echo [OK] LiveKit Client stopped
echo.

REM Final cleanup - kill any remaining node/python processes if needed
echo [7/7] Final cleanup...
REM Uncomment these if you want aggressive cleanup:
REM taskkill /IM python.exe /F 2>nul
REM taskkill /IM node.exe /F 2>nul

echo ========================================
echo ✅ ALL SERVICES STOPPED
echo ========================================
echo.
pause
