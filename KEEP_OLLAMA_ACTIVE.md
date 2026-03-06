# How to Keep Ollama Always Active

## Problem:
Ollama service stops randomly or doesn't start automatically on Windows boot.

## Solution 1: Run Ollama as Windows Service (BEST) ⭐⭐⭐⭐⭐

### Step 1: Install NSSM (Non-Sucking Service Manager)
```bash
# Download from: https://nssm.cc/download
# Or use chocolatey:
choco install nssm
```

### Step 2: Create Ollama Service
```bash
# Open CMD as Administrator
nssm install OllamaService "C:\Users\hp\AppData\Local\Programs\Ollama\ollama.exe" serve

# Configure service
nssm set OllamaService AppDirectory "C:\Users\hp\AppData\Local\Programs\Ollama"
nssm set OllamaService DisplayName "Ollama LLM Service"
nssm set OllamaService Description "Ollama local LLM server for AI interviews"
nssm set OllamaService Start SERVICE_AUTO_START
nssm set OllamaService AppStdout "C:\Users\hp\Hr_project_root\logs\ollama-stdout.log"
nssm set OllamaService AppStderr "C:\Users\hp\Hr_project_root\logs\ollama-stderr.log"

# Start service
nssm start OllamaService
```

### Step 3: Verify Service
```bash
# Check service status
nssm status OllamaService

# Or in Services app (Win+R → services.msc)
# Look for "Ollama LLM Service" - should be "Running" and "Automatic"
```

**Benefits:**
- ✅ Starts automatically on Windows boot
- ✅ Restarts automatically if crashes
- ✅ Runs in background (no console window)
- ✅ Logs to file for debugging

---

## Solution 2: Add to Windows Startup (Simple) ⭐⭐⭐

### Step 1: Create Startup Script
Save as `C:\Users\hp\start-ollama.bat`:
```batch
@echo off
start /min "" "C:\Users\hp\AppData\Local\Programs\Ollama\ollama.exe" serve
```

### Step 2: Add to Startup Folder
```bash
# Press Win+R, type: shell:startup
# Copy start-ollama.bat to the opened folder
```

**Benefits:**
- ✅ Simple setup
- ✅ Starts on login

**Cons:**
- ❌ Only starts when you login
- ❌ Doesn't restart if crashes

---

## Solution 3: Task Scheduler (Medium) ⭐⭐⭐⭐

### Step 1: Open Task Scheduler
```bash
Win+R → taskschd.msc
```

### Step 2: Create Task
1. Click "Create Task" (not Basic Task)
2. **General Tab:**
   - Name: `Ollama Service`
   - Run whether user is logged on or not: ✓
   - Run with highest privileges: ✓
3. **Triggers Tab:**
   - New → At startup
4. **Actions Tab:**
   - New → Start a program
   - Program: `C:\Users\hp\AppData\Local\Programs\Ollama\ollama.exe`
   - Arguments: `serve`
5. **Conditions Tab:**
   - Uncheck "Start only if on AC power"
6. **Settings Tab:**
   - If task fails, restart every: `1 minute`
   - Attempt to restart up to: `999 times`

**Benefits:**
- ✅ Starts on boot (before login)
- ✅ Auto-restarts on failure
- ✅ Built into Windows

---

## Solution 4: Add Ollama Check to START_ALL_SERVICES.bat ⭐⭐

I can add this to your startup script:

```batch
REM Check if Ollama is running
ollama list >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARNING] Ollama not running - starting it now...
    start /min "" ollama serve
    timeout /t 5 /nobreak >nul
)
echo [OK] Ollama is running
```

---

## Recommended Setup:

**Use Solution 1 (NSSM Service)** because:
1. Most reliable
2. Starts before login
3. Auto-restarts on crash
4. Logs errors for debugging
5. Professional production setup

**Plus add Groq backup** (already done ✅) so even if Ollama fails, interviews continue seamlessly.

---

## Verify Ollama is Always Running:

```bash
# Check if running
ollama list

# Check service status (if using NSSM)
nssm status OllamaService

# Test API
curl http://localhost:11434/api/tags
```

---

## Troubleshooting:

**Ollama stops after a few hours:**
- Increase timeout in service settings
- Check Windows Event Viewer for crash logs
- Ensure enough RAM (Ollama needs ~6GB for llama3.1:8b)

**Ollama doesn't start on boot:**
- Check service is set to "Automatic" start
- Verify path to ollama.exe is correct
- Run as Administrator

**Port 11434 already in use:**
```bash
# Find what's using the port
netstat -ano | findstr :11434

# Kill the process
taskkill /PID <PID> /F
```

---

## Want me to set up NSSM service for you?

Just say "setup Ollama service" and I'll create the batch file to do it automatically!
