# Production-Safe Interview System Upgrade

## Summary

The LiveKit AI interviewer has been upgraded with robustness, persistence, and recovery features while preserving all existing functionality (STT, TTS, LLM, turn detection, interruption handling).

---

## NEW MODULES CREATED

### 1. session_manager.py

**Purpose:** Persist interview state to survive disconnects and browser refreshes

**Key Functions:**
- `SessionManager` - Manages session lifecycle and persistence
- `save_session()` - Saves interview state to JSON file
- `load_session()` - Restores interview state from disk
- `serialize_interview_state()` - Converts InterviewState to JSON
- `deserialize_interview_state()` - Restores InterviewState from JSON

**Storage Location:** `sessions/<session_id>.json`

**Persisted Data:**
- Transcript history
- Current competency index
- Interview state (competencies, evidence, depth stages)
- Last question asked
- Start time and elapsed time
- Pause status

---

## MODIFICATIONS TO test_connect.py

### Section 1: Imports Added
```python
from difflib import SequenceMatcher
from llm_brain import Competency, Evidence, DepthStage
from session_manager import SessionManager, serialize_interview_state, deserialize_interview_state
```

### Section 2: New Attributes in __init__
```python
self.session_manager = SessionManager(room_name, session_id)
self.previous_transcript = ""
self.last_question_text = ""
self.inactivity_timer_task = None
self.disconnect_wait_task = None
self.candidate_identity = None
self.rambling_start_time = None
```

### Section 3: New Helper Methods

**_text_similarity()** - Calculate similarity between transcripts (85% threshold)
**_count_repeated_tokens()** - Detect repetitive speech (40% threshold)
**_count_valid_words()** - Count words with 3+ characters
**_reset_inactivity_timer()** - Reset silence monitoring
**_monitor_inactivity()** - Handle silence recovery (8s, 20s, 45s)
**_save_session_state()** - Persist current state
**_restore_session_state()** - Reload from session

### Section 4: Silence Recovery (Inactivity Monitoring)

**Behavior:**
- 8 seconds: "Take your time — would you like me to repeat the question?"
- 20 seconds: Repeat last question
- 45 seconds: "Let's pause here. We can continue when you're ready." + save session

**Implementation:** Async timer task that resets on speech detection

### Section 5: Short Answer Handling

**Trigger:** < 4 words OR yes/no answers
**Response:** "Could you elaborate a bit on that?"
**Effect:** Does NOT advance competency stage, does NOT call LLM

### Section 6: Repetition/Noise Filter

**Checks:**
- Transcript similarity > 85% with previous
- Repeated token ratio > 40%

**Action:** Ignore turn, do not call LLM

### Section 7: Low Content Filter

**Trigger:** < 3 valid words (3+ chars)
**Response:** "I may have misheard — could you repeat that?"
**Effect:** Does not process as valid turn

### Section 8: Rambling Control

**Trigger:** Continuous speech > 90 seconds
**Action:** Polite interruption: "That's helpful — focusing on your role specifically, what did you implement?"
**Implementation:** Tracks rambling_start_time, resets on silence > 500ms

### Section 9: Disconnect Handling

**Old Behavior:**
```python
@self.room.on("participant_disconnected")
def on_left(participant):
    asyncio.create_task(self.end_interview())
```

**New Behavior:**
```python
@self.room.on("participant_disconnected")
def on_left(participant):
    asyncio.create_task(self.handle_disconnect(participant))
```

**handle_disconnect() Flow:**
1. Save session state
2. Mark session as paused
3. Wait 90 seconds for reconnection
4. If timeout: end interview
5. If reconnect: cancel wait task, continue

### Section 10: Reconnection Flow

**In start_interview():**
1. Check for existing paused session
2. If found:
   - Restore interview_state (competencies, evidence, history)
   - Restore transcript
   - Cancel disconnect wait task
   - Say: "Welcome back — let's continue where we left off."
   - Repeat last question
3. If not found: Start new interview normally

**Key:** InterviewState is NOT reset on reconnection

### Section 11: Session Persistence

**Auto-save triggers:**
- After every bot response
- On disconnect
- On inactivity timeout
- On interview end

**Command line:**
```bash
# Start new interview
python test_connect.py --room interview123 --resume resume.txt --jd jd.txt

# Resume existing session
python test_connect.py --room interview123 --session-id <uuid>
```

---

## RECONNECTION FLOW DIAGRAM

```
Candidate disconnects
    ↓
Save session state
Mark as paused
    ↓
Wait 90 seconds
    ↓
    ├─→ Timeout → End interview gracefully
    │
    └─→ Candidate reconnects
            ↓
        Load session
        Restore state
        Cancel timeout
            ↓
        "Welcome back — let's continue where we left off."
            ↓
        Repeat last question
            ↓
        Continue interview
```

---

## SAFETY GUARANTEES

✓ No modifications to llm_brain.py
✓ No modifications to STT/TTS modules
✓ Audio thread remains non-blocking
✓ Interruption handling preserved
✓ All existing metrics intact
✓ Turn detection logic unchanged
✓ Guard layers only at decision points

---

## EXPECTED BEHAVIOR

The system now behaves like a production interview platform:

1. **Survives browser refresh** - Session persists to disk
2. **Survives internet drop** - 90-second reconnection window
3. **Resumes naturally** - "Welcome back" + repeat question
4. **Prevents awkward failures** - Filters noise, repetition, low content
5. **Guides stuck candidates** - Prompts on silence, asks for elaboration
6. **Handles rambling** - Polite interruption after 90 seconds
7. **Graceful degradation** - Saves state on all exit paths

---

## TESTING SCENARIOS

1. **Normal flow** - Should work exactly as before
2. **Browser refresh** - Candidate rejoins, interview continues
3. **Network drop** - 90-second window, then graceful end
4. **Long silence** - Prompts at 8s, repeats at 20s, pauses at 45s
5. **Short answers** - "Could you elaborate?"
6. **Rambling** - Polite interruption at 90s
7. **Noise/repetition** - Filtered automatically
8. **Low content** - "Could you repeat that?"

---

## FILES MODIFIED

1. **session_manager.py** (NEW)
2. **test_connect.py** (EXTENDED)

Total lines added: ~200
Total lines modified: ~15
Architecture: PRESERVED
