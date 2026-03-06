# Recording & Camera Enforcement Features

## Overview
Added mandatory recording and camera enforcement to the AI interview system.

## Features Added

### 1. Recording Warning Modal (Frontend)
- **File**: `livekit-client/meet/app/custom/RecordingWarning.tsx`
- Blocks UI on join with a consent modal
- Displays: "🔴 This Interview is Being Recorded"
- Candidate must click "I Understand & Agree" to proceed
- Cannot be dismissed without acknowledgment

### 2. Camera Status Monitor (Frontend)
- **File**: `livekit-client/meet/app/custom/CameraMonitor.tsx`
- Displays persistent red banner when camera is off
- Shows: "⚠️ Please turn on your camera to continue the interview"
- Updates in real-time as camera state changes

### 3. Camera Enforcement (Bot)
- **File**: `livekit-python-agent/camera_enforcer.py`
- Monitors candidate video track every 2 seconds
- Enforces 3-warning policy with automatic rejection

**Warning Timeline:**
- **15 seconds**: Warning 1 - "I notice your camera is off. Please turn on your camera to continue the interview."
- **35 seconds**: Warning 2 - "This is a video interview. Please enable your camera now, or we cannot proceed."
- **55 seconds**: Warning 3 - "Final reminder: turn on your camera within the next 10 seconds, or we will end this interview."
- **65 seconds**: Rejection - "Unfortunately, we cannot move forward without video. This interview is now concluded. Thank you."

### 4. Recording Manager (Bot)
- **File**: `livekit-python-agent/recording_manager.py`
- Starts recording when interview begins
- Stops recording when interview ends
- Logs recording intent (actual recording requires LiveKit Egress service)

### 5. Database Schema Update
- **File**: `init_database.py`
- Added `recording_url` column to `interview_sessions` table
- Stores recording file path/URL for later retrieval

## How It Works

### Interview Flow:
1. Candidate clicks meeting link
2. **Recording warning modal appears** (must acknowledge)
3. Browser requests camera/mic permissions
4. Candidate joins room
5. **Bot starts recording** via RecordingManager
6. **Bot starts camera monitoring** after 10 seconds
7. If camera is off → warnings begin at 15s, 35s, 55s
8. If still off at 65s → interview terminated
9. If camera turns on → warnings reset
10. Interview proceeds normally
11. **Recording stops** when interview ends

### Camera State Detection:
- Bot checks `remote_participants[candidate].track_publications`
- Looks for `TrackKind.KIND_VIDEO` with `muted=False`
- Updates every 2 seconds
- Warnings only trigger if camera stays off continuously

## Configuration

### Camera Warning Timings (camera_enforcer.py):
```python
# Wait 10s after interview starts before monitoring
await asyncio.sleep(10)

# Warning thresholds (seconds since camera turned off):
15  # Warning 1
35  # Warning 2
55  # Warning 3
65  # Rejection
```

### Recording Settings (recording_manager.py):
```python
self.livekit_api_url = "http://localhost:7880"
# For production: configure LiveKit Egress service
```

## Production Setup

### Enable Actual Recording:
1. Install LiveKit Egress service:
   ```bash
   docker run --rm -e LIVEKIT_URL=ws://localhost:7880 \
     -e LIVEKIT_API_KEY=devkey \
     -e LIVEKIT_API_SECRET=devsecret_123456789012345678901234567890 \
     livekit/egress
   ```

2. Uncomment API call in `recording_manager.py`:
   ```python
   async with session.post(
       f"{self.livekit_api_url}/twirp/livekit.Egress/StartRoomCompositeEgress",
       json=payload,
       auth=aiohttp.BasicAuth(self.api_key, self.api_secret)
   ) as resp:
       data = await resp.json()
       self.recording_id = data.get("egress_id")
   ```

3. Configure output path:
   ```python
   "output": {
       "file": {
           "filepath": f"recordings/{self.room_name}.mp4"
       }
   }
   ```

## Testing

### Test Camera Enforcement:
1. Join interview with camera off
2. Wait 15 seconds → hear warning 1
3. Wait 20 more seconds → hear warning 2
4. Wait 20 more seconds → hear warning 3
5. Wait 10 more seconds → interview ends

### Test Camera Recovery:
1. Join with camera off
2. Wait for warning 1
3. Turn camera on → warnings reset
4. Interview continues normally

### Test Recording Warning:
1. Open meeting link
2. Modal appears immediately
3. Cannot interact with UI until acknowledged
4. Click "I Understand & Agree"
5. Modal disappears, interview proceeds

## Files Modified

### New Files:
- `livekit-client/meet/app/custom/RecordingWarning.tsx`
- `livekit-client/meet/app/custom/CameraMonitor.tsx`
- `livekit-python-agent/camera_enforcer.py`
- `livekit-python-agent/recording_manager.py`

### Modified Files:
- `livekit-client/meet/app/custom/VideoConferenceClientImpl.tsx` (added components)
- `livekit-python-agent/test_connect.py` (integrated enforcer & recorder)
- `init_database.py` (added recording_url column)

## Notes

- Camera enforcement starts 10 seconds after interview begins (gives time for browser permissions)
- Warnings are spoken by the bot using TTS
- If candidate rejoins after disconnect, camera monitoring resumes
- Recording warning is shown on every join (no cookie/localStorage bypass)
- Frontend camera banner updates in real-time (1-second polling)
- Bot camera checks run every 2 seconds (lighter than per-frame checking)

## Troubleshooting

**Camera not detected:**
- Check browser permissions granted
- Verify video track is published (not just enabled locally)
- Check LiveKit connection state

**Recording not working:**
- Verify LiveKit Egress service is running
- Check API credentials match
- Ensure output directory exists and is writable

**Warnings not firing:**
- Check bot logs for "Camera monitoring started"
- Verify candidate_identity is set correctly
- Ensure interview_active is True
