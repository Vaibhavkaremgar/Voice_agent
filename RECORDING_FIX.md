# Recording Issue Fix

## Problem
LiveKit Egress service is crashing because it requires Redis, which is not configured.

## Quick Fix (Disable Recording)
Recording is **optional** - the interview works fine without it.

The code already handles this gracefully:
```
WARNING: LiveKit Egress service not running - recording disabled
INFO: Continuing interview without recording
```

## To Enable Recording (2 Options)

### Option 1: Use LiveKit Cloud (Recommended)
1. Sign up at https://cloud.livekit.io
2. Get API key and secret
3. Update `livekit.yaml` with cloud credentials
4. Recordings handled automatically

### Option 2: Setup Redis Locally
1. Install Redis:
   ```bash
   docker run -d -p 6379:6379 redis:latest
   ```

2. Update `livekit-local/egress-config.yaml`:
   ```yaml
   redis:
     address: localhost:6379
   ```

3. Restart Egress:
   ```bash
   cd livekit-local
   docker-compose -f docker-compose-egress.yml restart
   ```

## Current Status
✅ Interview system works perfectly
✅ Camera warnings work
✅ TTS/STT work
❌ Recording disabled (Egress crashes without Redis)

## Recommendation
**Use the system without recording for now**. It's fully functional and recordings can be added later if needed.
