# 🔒 Security Guide

## Overview

This document outlines security best practices for the Voice Agent HR Interview Platform.

---

## 🔑 API Keys & Secrets Management

### **Environment Variables**

All sensitive data is stored in environment variables. **NEVER** commit the `.env` file to Git.

### **Setup Instructions**

1. **Copy the template:**
   ```bash
   cp .env.example .env
   ```

2. **Fill in your actual API keys:**
   - Open `.env` in a text editor
   - Replace placeholder values with your real keys
   - Save the file

3. **Verify .gitignore:**
   - Ensure `.env` is listed in `.gitignore`
   - Check with: `git status` (should NOT show .env)

---

## 📋 Required API Keys

### **1. Groq API Key**
- **Purpose:** Cloud LLM fallback when Ollama models fail
- **Get it from:** https://console.groq.com/keys
- **Environment Variable:** `GROQ_API_KEY`
- **Example:** `gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`

### **2. Sarvam AI API Key**
- **Purpose:** Speech-to-Text and Text-to-Speech services
- **Get it from:** https://www.sarvam.ai/
- **Environment Variable:** `SARVAM_API_KEY`
- **Example:** `sk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`

### **3. LiveKit Credentials**
- **Purpose:** Video/Audio infrastructure
- **Get it from:** LiveKit Cloud dashboard or use local dev keys
- **Environment Variables:**
  - `LIVEKIT_API_KEY`
  - `LIVEKIT_API_SECRET`
  - `LIVEKIT_URL`

---

## 🚨 Security Checklist

### **Before Committing Code:**

- [ ] No API keys in code files
- [ ] `.env` file is in `.gitignore`
- [ ] Only `.env.example` is committed (with placeholders)
- [ ] No hardcoded passwords or secrets
- [ ] No database credentials in code
- [ ] Run: `git diff` to review changes

### **Before Deploying:**

- [ ] Environment variables set on server
- [ ] `.env` file has correct production values
- [ ] API keys are valid and active
- [ ] Secrets are not logged
- [ ] HTTPS enabled for production

### **Regular Maintenance:**

- [ ] Rotate API keys every 90 days
- [ ] Review access logs monthly
- [ ] Update dependencies regularly
- [ ] Monitor for security vulnerabilities

---

## 🛡️ Best Practices

### **1. Never Commit Secrets**
```bash
# ❌ BAD
API_KEY = "sk_live_1234567890"

# ✅ GOOD
API_KEY = os.getenv("API_KEY", "")
```

### **2. Use Different Keys for Dev/Prod**
- Development: Use test/sandbox API keys
- Production: Use production API keys
- Never mix them

### **3. Limit Key Permissions**
- Only grant necessary permissions
- Use read-only keys where possible
- Implement rate limiting

### **4. Secure Storage**
- Store `.env` file with restricted permissions: `chmod 600 .env`
- Use secret management tools in production (AWS Secrets Manager, HashiCorp Vault)
- Never email or share keys in plain text

### **5. Monitor Usage**
- Track API usage regularly
- Set up alerts for unusual activity
- Review access logs

---

## 🔄 Key Rotation Process

### **When to Rotate:**
- Every 90 days (recommended)
- After team member leaves
- If key is compromised
- Before major releases

### **How to Rotate:**

1. **Generate new key** from provider dashboard
2. **Update `.env` file** with new key
3. **Test application** thoroughly
4. **Deploy to production**
5. **Revoke old key** after 24 hours
6. **Document the change**

---

## 🚫 What NOT to Do

❌ Commit `.env` file to Git  
❌ Share API keys in Slack/Email  
❌ Hardcode secrets in code  
❌ Use production keys in development  
❌ Store keys in browser localStorage  
❌ Log API keys in console  
❌ Include keys in error messages  
❌ Push keys to public repositories  

---

## 📞 Security Incident Response

### **If a Key is Compromised:**

1. **Immediately revoke** the compromised key
2. **Generate new key** from provider
3. **Update all systems** with new key
4. **Review access logs** for unauthorized usage
5. **Document the incident**
6. **Notify team members**

### **Contact:**
- Security Team: security@yourcompany.com
- Emergency: +1-XXX-XXX-XXXX

---

## 🔍 Audit Trail

| Date | Action | Performed By | Notes |
|------|--------|--------------|-------|
| 2024-XX-XX | Initial security setup | DevOps Team | Created .env structure |
| | | | |

---

## 📚 Additional Resources

- [OWASP API Security Top 10](https://owasp.org/www-project-api-security/)
- [12-Factor App: Config](https://12factor.net/config)
- [AWS Secrets Manager](https://aws.amazon.com/secrets-manager/)
- [HashiCorp Vault](https://www.vaultproject.io/)

---

## ✅ Compliance

This project follows:
- OWASP Security Guidelines
- 12-Factor App Methodology
- Industry best practices for secret management

---

**Last Updated:** 2024-01-XX  
**Version:** 1.0  
**Maintained By:** DevOps Team
