@echo off
echo ========================================
echo Starting LiveKit Egress (Recording Service)
echo ========================================
echo.

cd livekit-local

echo Starting Egress container...
docker-compose -f docker-compose-egress.yml up -d

echo.
echo ========================================
echo Egress service started!
echo Recordings will be saved to: recordings/
echo ========================================
pause
