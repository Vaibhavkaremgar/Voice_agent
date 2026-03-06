# Voice_agent

## AI-Powered HR Interview Platform

An intelligent interview system powered by local Ollama LLMs and real-time video technology.

### 🚀 Features

- **5-Layer AI Intelligence**: Intent detection, chain-of-thought reasoning, dynamic memory, error recovery, output validation
- **Multi-Model Architecture**: Uses 3 local Ollama models (qwen2.5:1.5b, tinyllama, qwen2.5:0.5b) with Groq API fallback
- **Real-Time Video Interviews**: Powered by LiveKit for seamless communication
- **Automatic Recording**: Captures audio and video for review
- **Evidence-Based Evaluation**: Collects concrete evidence (projects, actions, metrics, constraints)
- **Smart Error Recovery**: Multi-tier system handles vague responses gracefully

### 🏗️ Architecture

```
Hr_project_root/
├── livekit-client/          # Next.js frontend
├── livekit-local/           # LiveKit server setup
├── livekit-python-agent/    # Python AI backend
├── recordings/              # Interview recordings
├── sessions/                # Session data
└── templates/               # HTML templates
```

### 🔧 Technology Stack

- **AI Models**: Ollama (qwen2.5, tinyllama), Groq API
- **Video/Audio**: LiveKit WebRTC
- **STT/TTS**: Sarvam AI
- **Backend**: Python 3.11, AsyncIO
- **Frontend**: Next.js, React, TypeScript
- **Database**: SQLite

### 🚀 Quick Start

```bash
# 1. Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# 2. Pull models
ollama pull qwen2.5:1.5b
ollama pull tinyllama
ollama pull qwen2.5:0.5b

# 3. Start Ollama server
ollama serve

# 4. Install dependencies
cd livekit-python-agent
pip install -r requirements.txt

# 5. Start services
START_ALL_SERVICES.bat
```

### 📊 Key Components

- **llm_brain.py**: Core AI interview logic with 5-layer intelligence
- **bot_join.py**: Bot joins LiveKit rooms
- **stt_sarvam.py**: Speech-to-Text processing
- **tts_sarvam.py**: Text-to-Speech generation
- **session_manager.py**: Interview session management

### 🎯 Model Priority Chain

```
qwen2.5:1.5b (Primary)
    ↓
tinyllama (Fallback 1)
    ↓
qwen2.5:0.5b (Fallback 2)
    ↓
Groq API (Cloud Fallback)
    ↓
Hardcoded Questions (Final Fallback)
```

### 📝 License

MIT License

### 🤝 Contributing

Contributions welcome! Please open an issue or submit a pull request.
