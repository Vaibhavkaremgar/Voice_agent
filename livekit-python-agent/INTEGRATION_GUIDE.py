"""
INTEGRATION GUIDE FOR test_connect.py
Add these modifications to make the system production-safe
"""

# ============================================================
# STEP 1: Add imports at the top
# ============================================================

# ADD THESE IMPORTS:
from session_manager import SessionManager
from safety_guards import SafetyGuards


# ============================================================
# STEP 2: Modify InterviewBot.__init__
# ============================================================

# REPLACE:
#     def __init__(self, room_name, resume_text, jd_text):
#         self.room_name = room_name
#         self.resume_text = resume_text
#         self.jd_text = jd_text

# WITH:
    def __init__(self, room_name, resume_text, jd_text):
        # Session persistence
        self.session_manager = SessionManager(room_name, resume_text, jd_text)
        self.room_name = room_name
        self.resume_text = resume_text or self.session_manager.data.get("resume_text", "")
        self.jd_text = jd_text or self.session_manager.data.get("jd_text", "")
        
        # Safety guards
        self.safety_guards = SafetyGuards()
        
        # Reconnect handling
        self.disconnect_wait_task = None
        self.is_reconnect = self.session_manager.is_reconnect()
        
        # ... rest of __init__ stays the same


# ============================================================
# STEP 3: Modify participant_disconnected handler
# ============================================================

# REPLACE:
#     @self.room.on("participant_disconnected")
#     def on_left(participant):
#         if not participant.identity.startswith("bot-"):
#             asyncio.create_task(self.end_interview())

# WITH:
    @self.room.on("participant_disconnected")
    def on_left(participant):
        if not participant.identity.startswith("bot-"):
            asyncio.create_task(self.handle_disconnect(participant.identity))


# ============================================================
# STEP 4: Add new methods to InterviewBot class
# ============================================================

# ADD THESE METHODS:

    async def handle_disconnect(self, participant_identity: str):
        """Handle candidate disconnect with reconnect grace period"""
        print(f"INFO: Candidate {participant_identity} disconnected")
        
        # Mark session as paused
        self.session_manager.mark_paused()
        
        # Wait 90 seconds for reconnect
        print("INFO: Waiting 90 seconds for reconnect...")
        await asyncio.sleep(90)
        
        # Check if still paused (not reconnected)
        if self.session_manager.data["status"] == "paused":
            print("INFO: Reconnect timeout - ending interview")
            await self.end_interview()
    
    async def handle_reconnect(self):
        """Handle candidate reconnection"""
        self.session_manager.mark_active()
        
        # Restore state
        self.interview_state.current_competency_idx = self.session_manager.data["current_competency_idx"]
        
        # Welcome back message
        last_question = self.session_manager.get_last_question()
        if last_question:
            welcome_msg = f"Welcome back — let's continue where we left off. {last_question}"
        else:
            welcome_msg = "Welcome back — let's continue the interview."
        
        await self.safe_speak(welcome_msg)
    
    async def check_silence_recovery(self):
        """Background task to check for prolonged silence"""
        while self.interview_active:
            await asyncio.sleep(2)
            
            if self.is_speaking or self.processing_speech:
                continue
            
            prompt = self.safety_guards.check_silence_duration(self.last_candidate_speech_time or 0)
            
            if prompt == "REPEAT_LAST_QUESTION":
                last_q = self.session_manager.get_last_question()
                if last_q:
                    await self.safe_speak(last_q)
            elif prompt == "PAUSE_INTERVIEW":
                await self.safe_speak("Let's pause here. We can continue when you're ready.")
                self.session_manager.mark_paused()
                self.interview_active = False
            elif prompt:
                await self.safe_speak(prompt)


# ============================================================
# STEP 5: Modify process_speech method
# ============================================================

# ADD AFTER: audio = np.concatenate(speech_chunks, axis=0).astype(np.float32)

            # Check for rambling
            speech_duration = len(audio) / SAMPLE_RATE
            if self.safety_guards.is_rambling(speech_duration):
                interrupt_msg = self.safety_guards.get_rambling_interrupt()
                await self.safe_speak(interrupt_msg)
                return

# ADD AFTER: text = await asyncio.to_thread(self._transcribe_in_chunks, audio)

            # Check for low content
            if self.safety_guards.is_low_content(text):
                prompt = self.safety_guards.get_low_content_prompt()
                await self.safe_speak(prompt)
                return
            
            # Check for repetition
            if self.safety_guards.is_repetition(text):
                print("DEBUG: Ignoring repetition")
                return
            
            # Check for short answer
            if self.safety_guards.is_short_answer(text):
                prompt = self.safety_guards.get_short_answer_prompt()
                await self.safe_speak(prompt)
                self.safety_guards.update_last_text(text)
                return
            
            # Update safety guards
            self.safety_guards.update_last_text(text)
            self.safety_guards.reset_turn()

# ADD AFTER: self.transcript.append({...})

            # Persist to session
            self.session_manager.update_transcript("candidate", text)


# ============================================================
# STEP 6: Modify start_interview method
# ============================================================

# ADD AT START OF start_interview():

        # Check if reconnect
        if self.is_reconnect:
            await self.handle_reconnect()
            return

# ADD AFTER: await self._speak_with_metrics(greeting)

        # Persist question
        self.session_manager.update_last_question(greeting)
        
        # Start silence recovery task
        asyncio.create_task(self.check_silence_recovery())


# ============================================================
# STEP 7: Modify LLM response section
# ============================================================

# ADD AFTER: reply = sanitize_text(reply)

            # Persist question
            self.session_manager.update_last_question(reply)


# ============================================================
# STEP 8: Modify end_interview method
# ============================================================

# ADD AT START OF end_interview():

        # Mark session as completed
        self.session_manager.mark_completed()


# ============================================================
# RECONNECT FLOW EXPLANATION
# ============================================================

"""
RECONNECT FLOW:

1. Candidate disconnects unexpectedly
   → participant_disconnected event fires
   → handle_disconnect() called
   → Session marked as "paused"
   → Bot waits 90 seconds

2. Candidate reconnects (same identity)
   → track_subscribed event fires
   → Bot detects is_reconnect = True
   → handle_reconnect() called
   → Session marked as "active"
   → Bot says: "Welcome back — let's continue where we left off. [last question]"
   → Interview continues from same competency

3. Timeout (no reconnect)
   → After 90 seconds
   → end_interview() called
   → Session marked as "completed"
   → Bot disconnects

SESSION PERSISTENCE:
- Every transcript entry saved to sessions/<session_id>.json
- Current competency index saved
- Last question saved
- Interview state serialized
- On reconnect: all state restored

SAFETY GUARDS:
- 8s silence → "Take your time..."
- 20s silence → Repeat question
- 45s silence → Pause interview
- Short answer (<4 words) → "Could you elaborate?"
- Repetition (>85% similar) → Ignored
- Rambling (>90s) → Polite interrupt
- Low content (<3 words) → "Could you repeat?"
"""
