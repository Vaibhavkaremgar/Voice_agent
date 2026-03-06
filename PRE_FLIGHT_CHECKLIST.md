# 🚀 PRE-FLIGHT CHECKLIST

Run through this checklist BEFORE executing `START_ALL_SERVICES.bat`

---

## ✅ 1. DOCKER DESKTOP
```cmd
docker --version
docker info
```
- [ ] Docker Desktop is installed
- [ ] Docker Desktop is **RUNNING** (check system tray)
- [ ] Docker daemon is responding

---

## ✅ 2. PYTHON DEPENDENCIES
```cmd
cd C:\Users\hp\Hr_project_root
python --version
pip list | findstr "flask livekit requests numpy"
```
- [ ] Python 3.8+ installed
- [ ] Flask installed
- [ ] LiveKit SDK installed
- [ ] Requests installed
- [ ] NumPy installed

**If missing, install:**
```cmd
pip install -r requirements.txt
```

---

## ✅ 3. NODE.JS & NPM PACKAGES
```cmd
cd C:\Users\hp\Hr_project_root\livekit-client\meet
node --version
npm --version
dir node_modules
```
- [ ] Node.js 16+ installed
- [ ] npm installed
- [ ] node_modules folder exists in `livekit-client/meet`

**If missing, install:**
```cmd
cd livekit-client\meet
npm install
```

---

## ✅ 4. OLLAMA LLM
```cmd
ollama --version
ollama list
```
- [ ] Ollama is installed
- [ ] Ollama service is running
- [ ] Model `llama3.1:8b` is downloaded

**If missing:**
```cmd
ollama pull llama3.1:8b
```

---

## ✅ 5. DATABASE INITIALIZATION
```cmd
cd C:\Users\hp\Hr_project_root
python init_database.py
```
- [ ] `interview_slots.db` file exists
- [ ] Database has available slots

**Check slots:**
```cmd
python check_slots.py
```

---

## ✅ 6. SARVAM AI API KEY
Check these files have your API key:
- [ ] `livekit-python-agent\stt_sarvam.py` (line 6)
- [ ] `livekit-python-agent\tts_sarvam.py` (line 9)

Should contain:
```python
SARVAM_API_KEY = "sk_hdh4f6qm_D0aAg7mSxeurBxRc0lW8kn1c"
```

---

## ✅ 7. LIVEKIT CONFIG
```cmd
type livekit-local\livekit.yaml
```
- [ ] `livekit.yaml` exists in `livekit-local` folder
- [ ] Contains webhook URL: `http://host.docker.internal:5001/webhook/livekit`
- [ ] Contains API key: `devkey`

---

## ✅ 8. PORT AVAILABILITY
Check no other services are using these ports:
```cmd
netstat -ano | findstr ":7880"
netstat -ano | findstr ":5000"
netstat -ano | findstr ":5001"
netstat -ano | findstr ":3000"
```
- [ ] Port 7880 is free (LiveKit)
- [ ] Port 5000 is free (Slot Booking)
- [ ] Port 5001 is free (Bot Manager)
- [ ] Port 3000 is free (Frontend)

**If ports are in use, kill the process or change ports in config**

---

## ✅ 9. INTERNET CONNECTION
- [ ] Internet is working (for Sarvam AI API calls)
- [ ] No firewall blocking outbound HTTPS to `api.sarvam.ai`

Test:
```cmd
curl https://api.sarvam.ai
```

---

## ✅ 10. FILE STRUCTURE
Verify these files exist:
```
Hr_project_root/
├── START_ALL_SERVICES.bat ✓
├── slot_booking_app.py ✓
├── bot_manager.py ✓
├── init_database.py ✓
├── requirements.txt ✓
├── livekit-local/
│   └── livekit.yaml ✓
├── livekit-client/
│   └── meet/
│       ├── package.json ✓
│       └── node_modules/ ✓
└── livekit-python-agent/
    ├── test_connect.py ✓
    ├── stt_sarvam.py ✓
    ├── tts_sarvam.py ✓
    └── llm_brain.py ✓
```

---

## 🚀 READY TO START?

If ALL checkboxes are checked, run:
```cmd
cd C:\Users\hp\Hr_project_root
START_ALL_SERVICES.bat
```

---

## 🔍 QUICK VERIFICATION SCRIPT

Run this to check everything at once:
```cmd
@echo off
echo === CHECKING PREREQUISITES ===
echo.
echo [1/10] Docker...
docker --version 2>nul && echo OK || echo MISSING
echo.
echo [2/10] Python...
python --version 2>nul && echo OK || echo MISSING
echo.
echo [3/10] Node.js...
node --version 2>nul && echo OK || echo MISSING
echo.
echo [4/10] Ollama...
ollama --version 2>nul && echo OK || echo MISSING
echo.
echo [5/10] Database...
if exist interview_slots.db (echo OK) else (echo MISSING)
echo.
echo [6/10] LiveKit Config...
if exist livekit-local\livekit.yaml (echo OK) else (echo MISSING)
echo.
echo [7/10] Python Agent...
if exist livekit-python-agent\test_connect.py (echo OK) else (echo MISSING)
echo.
echo [8/10] STT Module...
if exist livekit-python-agent\stt_sarvam.py (echo OK) else (echo MISSING)
echo.
echo [9/10] TTS Module...
if exist livekit-python-agent\tts_sarvam.py (echo OK) else (echo MISSING)
echo.
echo [10/10] Frontend...
if exist livekit-client\meet\package.json (echo OK) else (echo MISSING)
echo.
echo === CHECK COMPLETE ===
pause
```

Save this as `CHECK_PREREQUISITES.bat` and run it!
