# Service Status - AI Interview System

## ✅ All Services Running Successfully

### Docker Containers Status

| Service | Status | Ports | Purpose |
|---------|--------|-------|---------|
| **Redis** | ✅ Running | 6379 | Session storage & Egress queue |
| **LiveKit Server** | ✅ Running | 7880, 7881, 7882/udp | WebRTC media server |
| **LiveKit Egress** | ✅ Running | 9090 | Recording service |

### Configuration Fixed

#### 1. Redis Connection
- **Issue**: Redis was stopped
- **Fix**: Started Redis container
- **Status**: ✅ Connected at `host.docker.internal:6379`

#### 2. Egress Configuration
- **File**: `livekit-local/egress-config.yaml`
- **Fixed**: Changed Redis address from `redis:6379` to `host.docker.internal:6379`
- **Status**: ✅ Egress successfully connecting to Redis

#### 3. Groq API Integration
- **File**: `livekit-python-agent/llm_brain.py`
- **Added**: Groq API key (stored in .env file)
- **Model**: `llama-3.3-70b-versatile`
- **Status**: ✅ Active as backup LLM

### Recording Setup

**Recordings Directory**: `c:\Users\hp\Hr_project_root\recordings\`

**Recording Flow**:
1. Bot joins interview room
2. RecordingManager calls Egress API
3. Egress records video/audio composite
4. File saved as: `recordings/{room_name}.mp4`

**Egress Logs Confirm**:
```
✅ connecting to redis: host.docker.internal:6379
✅ service ready
✅ cpu available: 8.000000 max cost: 4.000000
```

### Camera Enforcement Summary

**3-Strike Policy**:
- 15s camera off → Warning 1
- 30s camera off → Warning 2  
- 45s camera off → Warning 3
- 55s camera off → Interview terminated

**Additional Rule**:
- Camera turned OFF 3 times (even if turned back on) → Immediate termination

### Service URLs

| Service | URL |
|---------|-----|
| Slot Booking | http://localhost:5000 |
| Bot Manager | http://localhost:5001 |
| LiveKit Client | http://localhost:3000 |
| LiveKit Server | ws://localhost:7880 |
| Egress API | http://localhost:9090 |
| Redis | localhost:6379 |

### LLM Configuration

**Primary**: Gemini Flash 8B
- Free tier: 15 req/min
- Fast response time

**Backup**: Groq (llama-3.3-70b-versatile)
- API Key: Active ✅
- Free tier: 30 req/min
- Extremely fast (~0.5s latency)

**Fallback**: Curated questions
- No network required
- Always available

### Next Steps

1. ✅ All services are running
2. ✅ Recording is configured
3. ✅ Redis is connected
4. ✅ Groq API is active

**Ready to test!**

Open booking page:
```
http://localhost:5000/?email=test@test.com&name=John&resume=Python%20dev&jd=Senior%20dev
```

### Troubleshooting

**If recording fails**:
```bash
# Check Egress logs
docker logs livekit-local-livekit-egress-1

# Restart Egress
docker restart livekit-local-livekit-egress-1

# Check Redis
docker ps | findstr redis
```

**If Redis disconnects**:
```bash
docker start redis
docker restart livekit-local-livekit-egress-1
```

### Files Modified

1. `livekit-local/egress-config.yaml` - Fixed Redis address
2. `livekit-python-agent/llm_brain.py` - Added Groq API key
