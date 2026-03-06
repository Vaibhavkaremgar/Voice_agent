# 🔐 SECURITY QUICK REFERENCE

## 🚀 QUICK START (New Developer)

```bash
# 1. Clone repository
git clone https://github.com/Viral2024-DigitalMarketing/Voice_agent.git
cd Voice_agent

# 2. Copy environment template
cp .env.example .env

# 3. Edit .env with your API keys
nano .env  # or use any text editor

# 4. Verify setup
python load_env.py

# 5. Run application
python your_app.py
```

---

## 📝 GET YOUR API KEYS

| Service | URL | Variable Name |
|---------|-----|---------------|
| **Groq** | https://console.groq.com/keys | `GROQ_API_KEY` |
| **Sarvam AI** | https://www.sarvam.ai/ | `SARVAM_API_KEY` |
| **LiveKit** | https://cloud.livekit.io/ | `LIVEKIT_API_KEY` |

---

## ⚠️ NEVER DO THIS

```bash
❌ git add .env
❌ git commit -m "added api keys"
❌ git push origin main
```

---

## ✅ ALWAYS DO THIS

```bash
✅ git status  # Check .env is NOT listed
✅ git diff    # Review changes before commit
✅ Keep .env local only
```

---

## 🔍 CHECK BEFORE COMMIT

```bash
# Run this command:
git status

# .env should NOT appear in the output
# If it does, DO NOT COMMIT!
```

---

## 🆘 EMERGENCY: I COMMITTED SECRETS!

```bash
# 1. IMMEDIATELY revoke all exposed keys
# 2. Generate new keys from provider dashboards
# 3. Update .env with new keys
# 4. Contact team lead
# 5. Use git filter-branch to remove from history
```

---

## 📞 HELP

- Read: `SECURITY.md`
- Check: `SECURITY_IMPLEMENTATION.md`
- Run: `python load_env.py`
- Ask: Team Lead

---

**Remember:** When in doubt, DON'T COMMIT!
