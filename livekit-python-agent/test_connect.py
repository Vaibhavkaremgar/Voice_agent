import argparse
import asyncio
import json
import random
import sys
import time
from conversation_timing import ThoughtState
from datetime import datetime
from difflib import SequenceMatcher

import numpy as np
from livekit import rtc
from livekit.api import AccessToken, VideoGrants

from llm_brain import (
    InterviewState, ask_llm, generate_closing, generate_greeting,
    Competency, Evidence, DepthStage,
)
from stt_sarvam import transcribe_audio
from tts_sarvam import speak_text
from session_manager import (
    SessionManager, serialize_interview_state, deserialize_interview_state,
)
from camera_monitor import CameraEnforcer
from bot_recorder import BotAudioRecorder
from recording_manager import RecordingManager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# 
# CONFIG
# 
LIVEKIT_URL   = "ws://localhost:7880"
API_KEY       = "devkey"
API_SECRET    = "devsecret_123456789012345678901234567890"
SAMPLE_RATE   = 48000
FRAME_MS      = 20          # LiveKit sends 20ms frames

# VAD / silence thresholds 
NOISE_FLOOR_INIT          = 80.0
NOISE_ALPHA               = 0.04
SPEECH_START_MULTIPLIER   = 2.8
SPEECH_START_FLOOR        = 180.0
SPEECH_CONTINUE_MULTIPLIER= 1.8
SPEECH_CONTINUE_FLOOR     = 120.0
BARGE_IN_MULTIPLIER       = 3.5
BARGE_IN_FLOOR            = 500.0
BARGE_IN_CONSECUTIVE_MS   = 200

BARGE_IN_FRAMES_REQUIRED  = max(1, BARGE_IN_CONSECUTIVE_MS // FRAME_MS)

# Utterance timing 
MIN_SPEECH_SECONDS        = 0.3
SHORT_PAUSE_MS            = 1800
FINAL_PAUSE_MS            = 2800
MAX_TURN_SECONDS          = 90.0
ECHO_GUARD_MS             = 600
PREROLL_MS                = 400

# Inactivity prompting 
INACTIVITY_FIRST_PROMPT_S = 12
INACTIVITY_REPEAT_S       = 15
INACTIVITY_PAUSE_S        = 30


# 
# HELPERS
# 

def sanitize_text(text: str) -> str:
    if not text:
        return ""
    text = (
        text.replace("\u2019", "'")
            .replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\n", " ")
            .strip()
    )
    # Safety net: strip any structural labels Ollama might have left
    # e.g. "ACKNOWLEDGEMENT: ...", "FOLLOW-UP QUESTION: ...", "FOURTH QUESTION (...): ..."
    import re as _re
    text = _re.sub(
        r'^[A-Z][A-Z0-9 _\-\(\)]{3,}:\s*',
        '', text, flags=_re.IGNORECASE
    ).strip()
    return text


def classify_transcript(text: str) -> str:
    """
    Returns one of: EMPTY | GARBLED | VALID
    
    REMOVED FRAGMENT classification - all speech is now passed through!
    Only reject truly garbled (high repetition) content.
    """
    if not text or len(text.strip()) == 0:
        return "EMPTY"

    words = text.split()
    
    # High repetition  garbage STT output
    unique_ratio = len(set(words)) / max(len(words), 1)
    if unique_ratio < 0.40:
        return "GARBLED"

    return "VALID"


# 
# BOT CLASS
# 

class InterviewBot:
    def __init__(self, room_name, resume_text, jd_text, session_id=None):
        self.room_name     = room_name
        self.resume_text   = resume_text
        self.jd_text       = jd_text
        self.room          = None
        self.identity      = f"bot-{room_name}"

        self.thought_state        = ThoughtState()
        self.partial_transcript   = ""
        self.session_manager      = SessionManager(room_name, session_id)
        self.previous_transcript  = ""
        self.last_question_text   = ""
        self.inactivity_timer_task= None
        self.inactivity_repeat_count = 0
        self.disconnect_wait_task = None
        self.candidate_identity   = None
        self.rambling_start_time  = None
        self.prosody_complete     = False
        self.last_energy          = 0.0

        # Speaking / interruption state
        self.is_speaking              = False
        self.speaking_lock            = asyncio.Lock()
        self.interrupt_tts_requested  = False
        self.enable_barge_in          = True  # Can be disabled for urgent warnings
        self.last_bot_speech_time     = None
        self.last_bot_speech_end_time = 0.0

        # Audio track lifecycle
        self.audio_task: asyncio.Task = None
        self.calibrated_noise_floor: float = NOISE_FLOOR_INIT

        # Conversation state
        self.transcript                  = []
        self.last_candidate_speech_time  = None
        self.last_candidate_voice_activity = 0.0

        # Interview lifecycle
        self.start_time        = None
        self.interview_active  = True
        self.interview_started = False
        self.wrap_up_mode      = False  # Set to True after 20 minutes
        self.interview_state   = InterviewState(
            resume_text=resume_text, jd_text=jd_text
        )

        # Processing state
        self.processing_speech    = False
        self.awaiting_bot_response= False
        self.pending_response_task= None
        self.resume_cancel_frames = 0   # consecutive frames of speech during thinking phase

        # Thinking sounds  played while LLM is processing so silence gap feels human
        # Use full natural phrases so TTS reads them as words, not letter-by-letter
        # Rotate through them so the same one isn't repeated back to back
        self.thinking_sounds = [
            "Sure, give me a moment.",
            "Okay, let me think about that.",
            "Right, interesting.",
            "I see, yeah.",
            "Got it, one sec.",
            "Mm-hmm, okay.",
            "Yep, makes sense.",
        ]
        self._last_thinking_sound_idx = -1

        self.metrics = {
            "stt_ok": 0, "stt_fail": 0,
            "llm_ok": 0, "llm_fail": 0,
            "tts_calls": 0,
            "stt_latency_sum": 0.0,
            "llm_latency_sum": 0.0,
            "tts_latency_sum": 0.0,
        }

        # Camera enforcement
        self.camera_enforcer = CameraEnforcer(self)
        
        # Recording (bot-side primary, Egress fallback)
        self.bot_recorder = BotAudioRecorder(room_name)
        self.recording_manager = RecordingManager(room_name)

        print(f"INFO: Bot initialized for room: {room_name}")

    # utilities 

    def _text_similarity(self, a: str, b: str) -> float:
        return SequenceMatcher(None, a.lower(), b.lower()).ratio()

    def _count_repeated_tokens(self, text: str) -> float:
        words = text.lower().split()
        if len(words) < 3:
            return 0.0
        return 1.0 - len(set(words)) / len(words)

    def _count_valid_words(self, text: str) -> int:
        return len([w for w in text.split() if len(w) >= 3])

    # inactivity 

    def _reset_inactivity_timer(self):
        if self.inactivity_timer_task:
            self.inactivity_timer_task.cancel()
        self.inactivity_repeat_count = 0
        self.inactivity_timer_task = asyncio.create_task(
            self._monitor_inactivity()
        )

    async def _monitor_inactivity(self):
        try:
            await asyncio.sleep(INACTIVITY_FIRST_PROMPT_S)

            # CRITICAL FIX: Don't fire inactivity prompt if:
            # - Bot is currently speaking
            # - Bot is currently processing/waiting for LLM response
            # - A pending response task is still running
            if (
                not self.interview_active
                or self.is_speaking
                or self.awaiting_bot_response
                or (self.pending_response_task and not self.pending_response_task.done())
            ):
                return

            self.inactivity_repeat_count += 1
            if self.inactivity_repeat_count <= 2:
                prompt = "Take your time â€” would you like me to repeat the question?"
                await self._record_transcript("bot", prompt)
                await self.safe_speak(prompt)
            else:
                await self._inactivity_move_on()
                return

            await asyncio.sleep(INACTIVITY_REPEAT_S)
            if (
                not self.interview_active
                or self.is_speaking
                or self.awaiting_bot_response
                or (self.pending_response_task and not self.pending_response_task.done())
            ):
                return

            if self.last_question_text:
                self.inactivity_repeat_count += 1
                if self.inactivity_repeat_count <= 2:
                    await self.safe_speak(self.last_question_text)
                else:
                    await self._inactivity_move_on()
                    return

            await asyncio.sleep(INACTIVITY_PAUSE_S)
            if self.interview_active and not self.is_speaking and not self.awaiting_bot_response:
                await self._inactivity_move_on()

        except asyncio.CancelledError:
            pass

    async def _inactivity_move_on(self):
        if not self.interview_active or self.is_speaking:
            return
        print("INFO: Inactivity limit reached â€” moving to next question")
        try:
            nudge = "The candidate was silent. Please move on to the next relevant question."
            reply = await ask_llm(user_text=nudge, state=self.interview_state)
            reply = sanitize_text(reply)
            if reply:
                self.last_question_text = reply
                await self._record_transcript("bot", reply)
                self.inactivity_repeat_count = 0
                await self.safe_speak(reply)
                self._reset_inactivity_timer()
        except Exception as e:
            print(f"ERROR: _inactivity_move_on failed: {e}")

    # session 

    def _save_session_state(self):
        bot_state = {
            "transcript": self.transcript,
            "current_competency_idx": self.interview_state.current_competency_idx,
            "start_time": self.start_time,
            "interview_state_data": serialize_interview_state(self.interview_state),
        }
        self.session_manager.last_question = self.last_question_text
        self.session_manager.save_session(bot_state)

    def _restore_session_state(self, session_data: dict):
        self.transcript       = session_data.get("transcript", [])
        self.start_time       = session_data.get("start_time", time.time())
        self.last_question_text = session_data.get("last_question", "")
        state_data = session_data.get("interview_state_data")
        if state_data:
            self.interview_state = deserialize_interview_state(
                state_data, InterviewState, Competency, Evidence, DepthStage
            )

    # speaking / TTS 

    def set_speaking_state(self, is_speaking: bool):
        self.is_speaking = is_speaking
        if is_speaking:
            self.last_bot_speech_time    = time.time()
            self.interrupt_tts_requested = False
        else:
            self.last_bot_speech_end_time = time.time()
        print(f"INFO: Speaking state: {is_speaking}")

    def should_stop_tts(self) -> bool:
        return self.interrupt_tts_requested or not self.interview_active

    def _cancel_pending_response(self):
        if self.pending_response_task and not self.pending_response_task.done():
            self.pending_response_task.cancel()
        self.pending_response_task    = None
        self.awaiting_bot_response    = False

    def _log_metrics_snapshot(self):
        stt_avg = self.metrics["stt_latency_sum"] / max(1, self.metrics["stt_ok"])
        llm_avg = self.metrics["llm_latency_sum"] / max(1, self.metrics["llm_ok"])
        tts_avg = self.metrics["tts_latency_sum"] / max(1, self.metrics["tts_calls"])
        print(
            f"METRICS stt_ok={self.metrics['stt_ok']} stt_fail={self.metrics['stt_fail']} "
            f"stt_avg={stt_avg:.2f}s llm_ok={self.metrics['llm_ok']} "
            f"llm_fail={self.metrics['llm_fail']} llm_avg={llm_avg:.2f}s "
            f"tts_calls={self.metrics['tts_calls']} tts_avg={tts_avg:.2f}s"
        )

    async def _publish_transcript_event(self, speaker: str, text: str):
        """
        Broadcast transcript updates to all room participants.
        Frontend listens on topic='transcript' and renders a dedicated tile.
        """
        if not self.room or not text:
            return

        payload = {
            "type": "transcript",
            "speaker": speaker,
            "text": text,
            "timestamp": datetime.now().isoformat(),
        }

        try:
            await self.room.local_participant.publish_data(
                json.dumps(payload),
                reliable=True,
                topic="transcript",
            )
        except Exception as e:
            print(f"WARNING: Failed to publish transcript event: {e}")

    async def _record_transcript(self, speaker: str, text: str):
        text = sanitize_text(text)
        if not text:
            return

        self.transcript.append({
            "speaker": speaker,
            "text": text,
            "timestamp": datetime.now().isoformat(),
        })
        # Persist quickly so session-based backfill can recover every line.
        try:
            self._save_session_state()
        except Exception as e:
            print(f"WARNING: Failed to persist transcript line: {e}")
        await self._publish_transcript_event(speaker, text)

    async def _speak_with_metrics(self, text: str):
        start = time.time()
        self.metrics["tts_calls"] += 1
        await speak_text(
            self.room,
            text,
            speaking_callback=self.set_speaking_state,
            should_stop_callback=self.should_stop_tts,
        )
        self.metrics["tts_latency_sum"] += time.time() - start

    async def safe_speak(self, text: str):
        text = sanitize_text(text)
        if text:
            async with self.speaking_lock:
                await self._speak_with_metrics(text)

    async def safe_speak_priority(self, text: str):
        """
        High-priority speak â€” used for camera warnings.
        Interrupts any ongoing TTS immediately, cancels pending LLM tasks,
        acquires the lock, then speaks. The regular conversation resumes after.
        """
        text = sanitize_text(text)
        if not text:
            return

        # 1. Interrupt any currently playing TTS
        if self.is_speaking:
            self.interrupt_tts_requested = True
            # Give TTS a moment to stop
            await asyncio.sleep(0.3)

        # 2. Cancel any pending LLM/response task
        self._cancel_pending_response()

        # 3. Small gap so the interrupt is clean before camera warning starts
        await asyncio.sleep(0.2)

        # 4. Speak the priority message (acquire lock normally)
        async with self.speaking_lock:
            self.interrupt_tts_requested = False
            await self._speak_with_metrics(text)

    async def speak_camera_warning(self, text: str):
        """
        Called by CameraEnforcer for camera-off warnings.
        Uses priority speak so it never overlaps with ongoing interview audio.
        Update camera_monitor.py to call bot.speak_camera_warning(msg)
        instead of bot.safe_speak(msg) or asyncio.create_task(bot.safe_speak(msg)).
        """
        await self.safe_speak_priority(text)

    # STT 

    def _transcribe_in_chunks(self, audio_float32: np.ndarray) -> str:
        """
        Transcribe audio, splitting into â‰¤10s chunks only if very long.
        For normal interview answers (1â€“30s) this is a single API call.
        """
        chunk_seconds = 10.0
        chunk_samples = int(SAMPLE_RATE * chunk_seconds)
        parts = []

        for start in range(0, len(audio_float32), chunk_samples):
            segment = audio_float32[start : start + chunk_samples]
            if len(segment) == 0:
                continue
            result = transcribe_audio(segment)
            if isinstance(result, tuple):
                text, success = result
                if success and text and text.strip():
                    parts.append(text.strip())
            else:
                text = (result or "").strip()
                if text:
                    parts.append(text)

        return " ".join(parts) if parts else ""

    # AUDIO HANDLING (core VAD loop) 

    async def handle_audio(self, track: rtc.RemoteAudioTrack):
        print("INFO: Audio track subscribed, starting listener")

        if self.is_speaking:
            print("INFO: handle_audio â€” resetting stale is_speaking=True on new track")
            self.is_speaking             = False
            self.interrupt_tts_requested = False
            self.last_bot_speech_end_time = time.time()

        stream = rtc.AudioStream(track)

        # state 
        speech_chunks: list        = []
        speech_sample_count: int   = 0
        speech_detected: bool      = False
        preroll_frames: list       = []
        silence_ms: float          = 0.0
        barge_in_frames: int       = 0

        noise_floor: float         = self.calibrated_noise_floor

        # debug counters
        frames_received: int = 0
        last_debug_time: float = time.time()

        preroll_frame_limit = max(1, PREROLL_MS // FRAME_MS)
        min_samples_for_stt = int(SAMPLE_RATE * MIN_SPEECH_SECONDS)
        hard_cap_samples    = int(SAMPLE_RATE * MAX_TURN_SECONDS)

        # CALIBRATION PHASE 
        calibration_frames = 0
        calibration_target = 100  # 2 seconds worth
        calibration_sum    = 0.0
        calibrating        = True
        print("INFO: VAD calibrating noise floor for 2s...")

        # main loop 
        async for event in stream:
            frames_received += 1

            now = time.time()

            # Calibration: measure real room noise 
            if calibrating:
                samples_cal = np.frombuffer(event.frame.data, dtype=np.int16)
                calibration_sum += float(np.mean(np.abs(samples_cal)))
                calibration_frames += 1
                if calibration_frames >= calibration_target:
                    measured = calibration_sum / calibration_frames
                    noise_floor = max(20.0, min(measured * 1.2, 200.0))
                    self.calibrated_noise_floor = noise_floor
                    calibrating = False
                    print(
                        f"INFO: Noise floor calibrated: measured={measured:.1f} "
                        f"using={noise_floor:.1f}"
                    )
                continue

            # Periodic debug (every 5 s)
            if now - last_debug_time >= 5.0:
                speech_start_thresh = max(
                    SPEECH_START_FLOOR, noise_floor * SPEECH_START_MULTIPLIER
                )
                print(
                    f"DEBUG: frames={frames_received} "
                    f"noise_floor={noise_floor:.1f} "
                    f"speech_thresh={speech_start_thresh:.1f} "
                    f"speech_detected={speech_detected} "
                    f"buffered={speech_sample_count/SAMPLE_RATE:.2f}s "
                    f"silence={silence_ms:.0f}ms "
                    f"is_speaking={self.is_speaking}"
                )
                last_debug_time = now
                frames_received = 0

            if not self.room or self.room.connection_state != rtc.ConnectionState.CONN_CONNECTED:
                break
            if not self.interview_active:
                break

            # raw frame energy 
            samples = np.frombuffer(event.frame.data, dtype=np.int16)
            energy  = float(np.mean(np.abs(samples)))
            
            # Write to bot recorder
            if self.bot_recorder.is_recording:
                self.bot_recorder.write_audio(event.frame.data)

            # adaptive noise floor (only update when NOT in speech) 
            if not speech_detected:
                noise_floor = noise_floor * (1 - NOISE_ALPHA) + energy * NOISE_ALPHA
                self.calibrated_noise_floor = noise_floor

            # derived thresholds 
            speech_start_thresh    = max(SPEECH_START_FLOOR,    noise_floor * SPEECH_START_MULTIPLIER)
            speech_continue_thresh = max(SPEECH_CONTINUE_FLOOR, noise_floor * SPEECH_CONTINUE_MULTIPLIER)
            barge_in_thresh        = max(BARGE_IN_FLOOR,         noise_floor * BARGE_IN_MULTIPLIER)

            # barge-in detection (while bot is speaking) 
            if self.is_speaking and self.enable_barge_in:
                if energy >= barge_in_thresh:
                    barge_in_frames += 1
                    if (
                        barge_in_frames >= BARGE_IN_FRAMES_REQUIRED
                        and not self.interrupt_tts_requested
                    ):
                        print(
                            f"INFO: Candidate barge-in detected "
                            f"(energy={energy:.0f} >= {barge_in_thresh:.0f}, "
                            f"frames={barge_in_frames}), interrupting TTS"
                        )
                        self.interrupt_tts_requested = True
                        self._cancel_pending_response()
                else:
                    barge_in_frames = max(0, barge_in_frames - 1)
                continue

            # reset barge-in counter when bot is not speaking 
            barge_in_frames = 0

            # echo guard  skip audio immediately after bot finishes 
            ms_since_bot_stopped = (now - self.last_bot_speech_end_time) * 1000
            if self.last_bot_speech_end_time and ms_since_bot_stopped < ECHO_GUARD_MS:
                continue

            # cancel pending response if candidate resumes (sustained speech only) 
            if self.awaiting_bot_response and energy > speech_start_thresh:
                self.resume_cancel_frames += 1
                if self.resume_cancel_frames >= 8:
                    print("DEBUG: Candidate resumed during response delay â€” cancelling reply")
                    self._cancel_pending_response()
                    self.resume_cancel_frames = 0
            else:
                self.resume_cancel_frames = max(0, self.resume_cancel_frames - 1)

            # float32 conversion 
            frame_f32 = samples.astype(np.float32) / 32768.0

            # pre-roll buffer (audio just before speech starts) 
            preroll_frames.append(frame_f32)
            if len(preroll_frames) > preroll_frame_limit:
                preroll_frames = preroll_frames[-preroll_frame_limit:]

            # prosody: detect falling energy (end-of-sentence cadence) 
            if speech_detected and self.last_energy > 0:
                self.prosody_complete = energy < self.last_energy * 0.50
            self.last_energy = energy

            # 
            # SPEECH START
            # 
            if not speech_detected:
                if energy >= speech_start_thresh:
                    speech_detected = True
                    silence_ms      = 0.0
                    if preroll_frames:
                        speech_chunks.extend(preroll_frames)
                        speech_sample_count += sum(len(f) for f in preroll_frames)
                        preroll_frames.clear()
                    self.last_candidate_voice_activity = now
                    self._reset_inactivity_timer()
                    if not self.rambling_start_time:
                        self.rambling_start_time = now
                    print(f"DEBUG: Speech START (energy={energy:.0f} >= {speech_start_thresh:.0f})")
                continue

            # 
            # SPEECH ACTIVE  accumulate or increment silence counter
            # 
            if energy >= speech_continue_thresh:
                speech_chunks.append(frame_f32)
                speech_sample_count += len(frame_f32)
                silence_ms = 0.0
                self.last_candidate_voice_activity = now

                if (
                    self.rambling_start_time
                    and (now - self.rambling_start_time) > MAX_TURN_SECONDS
                    and not self.is_speaking
                    and speech_sample_count >= min_samples_for_stt
                ):
                    print("INFO: Rambling guard triggered â€” processing partial turn")
                    self.rambling_start_time = None
                    chunks_copy = speech_chunks[:]
                    speech_chunks.clear()
                    speech_sample_count = 0
                    speech_detected     = False
                    preroll_frames.clear()
                    silence_ms = 0.0
                    prompt = "That's really helpful â€” focusing on your direct role, what did you personally implement?"
                    await self._record_transcript("bot", prompt)
                    await self.safe_speak(prompt)
                    continue
            else:
                speech_chunks.append(frame_f32)
                speech_sample_count += len(frame_f32)
                silence_ms += FRAME_MS
                if silence_ms > 600 and self.rambling_start_time:
                    self.rambling_start_time = None
                    
            turn_ms = (speech_sample_count / SAMPLE_RATE) * 1000.0

            has_enough_audio = speech_sample_count >= min_samples_for_stt
            force_finalize = speech_sample_count >= hard_cap_samples

            should_finalize = False

            if has_enough_audio:

                # Short answers need more silence to avoid cutting words
                if turn_ms < 1500:
                    required_silence = 900
                else:
                    required_silence = 600

                if silence_ms >= required_silence:
                    should_finalize = True

                elif force_finalize:
                    should_finalize = True
                    print(
                        f"INFO: Finalize â€” hard cap reached ({turn_ms/1000:.1f}s)"
                    )

            if should_finalize and not self.processing_speech:
                chunks_copy = speech_chunks[:]
                speech_chunks.clear()
                speech_sample_count = 0
                speech_detected     = False
                preroll_frames.clear()
                silence_ms          = 0.0
                self.rambling_start_time = None
                self.pending_response_task = asyncio.create_task(
                    self.process_speech(chunks_copy)
                )

    # PROCESS SPEECH 

    async def process_speech(self, speech_chunks: list):
        if self.processing_speech:
            print("DEBUG: Already processing â€” skipping duplicate")
            return
        self.processing_speech = True

        try:
            self.pending_response_task = asyncio.current_task()

            if not speech_chunks:
                print("DEBUG: No speech chunks, returning")
                return

            audio = np.concatenate(speech_chunks, axis=0).astype(np.float32)
            duration = len(audio) / SAMPLE_RATE
            print(f"DEBUG: Processing {duration:.2f}s of audio for STT")

            # STT 
            stt_start = time.time()
            text = await asyncio.to_thread(self._transcribe_in_chunks, audio)
            stt_latency = time.time() - stt_start

            if not text or len(text.strip()) < 2:
                self.metrics["stt_fail"] += 1
                print(f"DEBUG: STT returned empty: '{text}'")
                return

            print(f"CANDIDATE RAW STT: '{text}' (latency={stt_latency:.2f}s)")

            # quality classification 
            state = classify_transcript(text)

            if state == "EMPTY":
                return

            if state == "GARBLED":
                print(f"DEBUG: Garbled transcript, discarding: '{text}'")
                self.metrics["stt_fail"] += 1
                return

            # VALID transcript 
            self.metrics["stt_ok"] += 1
            self.metrics["stt_latency_sum"] += stt_latency

            # repetition filter 
            if self.previous_transcript:
                sim         = self._text_similarity(text, self.previous_transcript)
                repeat_ratio= self._count_repeated_tokens(text)
                if sim > 0.85 or repeat_ratio > 0.45:
                    print(f"DEBUG: Repetition detected (sim={sim:.2f}) â€” ignoring")
                    return

            self.previous_transcript = text
            self.partial_transcript  = text
            self.thought_state.update(text)
            self.last_candidate_speech_time    = time.time()
            self.last_candidate_voice_activity = self.last_candidate_speech_time
            self._reset_inactivity_timer()

            print(f"CANDIDATE FINAL: {text}")

            await self._record_transcript("candidate", text)

            # 
            # META / AUDIBILITY QUESTIONS  handle before LLM
            # 
            META_PHRASES = [
                "am i audible", "can you hear me", "are you there", "is this working",
                "can you hear", "am i coming through", "is my mic",
                "repeat the question", "can you repeat", "please repeat", "say that again",
                "what was the question", "what did you ask", "what is the question",
                "i didn't hear", "i couldn't hear", "didn't catch",
                "come again", "say again", "pardon", "what did you say",
                "could you say that", "can you say that again", "sorry what",
            ]
            text_lower_check = text.lower()
            if any(phrase in text_lower_check for phrase in META_PHRASES):
                print(f"DEBUG: Meta/audibility question detected â€” responding contextually")
                if self.last_question_text:
                    prompt = f"Yes, I can hear you clearly! My last question was: {self.last_question_text}"
                    await self._record_transcript("bot", prompt)
                    await self.safe_speak(prompt)
                else:
                    prompt = "Yes, I can hear you clearly! Please go ahead and tell me about a recent project."
                    await self._record_transcript("bot", prompt)
                    await self.safe_speak(prompt)
                return

            # struggle indicators 
            struggle_indicators = [
                "not sure", "don't know", "cant remember",
                "skip this", "move on", "next question",
                "i am a fresher", "no experience",
            ]
            is_struggle = any(s in text.lower() for s in struggle_indicators)

            # human-like thinking delay 
            words      = len(text.split())
            base_delay = 0.4 + min(0.4, words / 120.0)
            jitter     = random.uniform(0.0, 0.2)
            response_delay = base_delay + jitter

            print(f"DEBUG: Thinking for {response_delay:.2f}s before replying")
            self.awaiting_bot_response = True
            await asyncio.sleep(response_delay)
            self.awaiting_bot_response = False

            # Only cancel if candidate has been speaking for 8+ consecutive frames
            # (handled in handle_audio via resume_cancel_frames)
            # Here just check if they resumed very recently with sustained speech
            if self.resume_cancel_frames >= 8:
                print("DEBUG: Candidate resumed (sustained) â€” skipping response")
                self.resume_cancel_frames = 0
                return

            # LLM call with thinking sound 
            if is_struggle:
                print("DEBUG: Struggle detected â€” using empathetic fallback")
                self.interview_state.add_turn("candidate", text)
                if self.interview_state.should_close():
                    self.interview_state.closing_triggered = True
                    reply = "__CLOSING__:" + sanitize_text(generate_closing())
                else:
                    reply = random.choice([
                        "No problem. What technologies are you most comfortable using day to day?",
                        "That's okay. Tell me about your most recent project in as much detail as you like.",
                        "Understood. What programming languages do you work with regularly?",
                    ])
                    self.interview_state.add_turn("interviewer", reply)
            else:
                print("DEBUG: Calling LLM for response")
                llm_start = time.time()

                # Play thinking sound while LLM runs 
                # Pick a different one each time so it doesn't feel robotic
                available = [
                    (i, s) for i, s in enumerate(self.thinking_sounds)
                    if i != self._last_thinking_sound_idx
                ]
                idx, thinking_sound = random.choice(available)
                self._last_thinking_sound_idx = idx
                thinking_task  = asyncio.create_task(self.safe_speak(thinking_sound))

                try:
                    reply = await ask_llm(user_text=text, state=self.interview_state)
                    self.metrics["llm_ok"]          += 1
                    self.metrics["llm_latency_sum"] += time.time() - llm_start
                    print(f"DEBUG: LLM returned: {reply}")
                except Exception as e:
                    self.metrics["llm_fail"] += 1
                    print(f"ERROR: LLM failed: {e}")
                    # All LLM models failed  use curated stage fallback, never generic
                    comp = self.interview_state.get_current_competency()
                    if comp:
                        from llm_brain import FALLBACK_BY_STAGE
                        stage_key = comp.depth_stage.value
                        fallbacks = FALLBACK_BY_STAGE.get(stage_key, FALLBACK_BY_STAGE["example"])
                        reply = fallbacks[comp.turns_spent % len(fallbacks)]
                    else:
                        reply = "Can you walk me through a specific project from your experience?"

                # Wait for thinking sound to finish before speaking reply
                try:
                    await thinking_task
                except Exception:
                    pass

            reply = sanitize_text(reply)
            if not reply:
                print("DEBUG: Reply empty after sanitization")
                return

            # Check for closing sentinel 
            is_closing = False
            if reply.startswith("__CLOSING__:"):
                is_closing = True
                reply = reply[len("__CLOSING__:"):]
                reply = sanitize_text(reply)
                print(f"INFO: Closing interview after {self.interview_state.total_questions_asked} questions")

            # Natural post-LLM pause 
            post_llm_delay = random.uniform(0.3, 0.5)
            print(f"DEBUG: Post-LLM pause {post_llm_delay:.2f}s before speaking")
            await asyncio.sleep(post_llm_delay)

            # Bail only if candidate is actively speaking (sustained, not a cough)
            if self.resume_cancel_frames >= 8:
                print("DEBUG: Candidate speaking â€” cancelling reply after LLM pause")
                self.resume_cancel_frames = 0
                return

            self.last_question_text = reply
            await self._record_transcript("bot", reply)

            await self.safe_speak(reply)

            # End interview if closing was triggered 
            if is_closing and self.interview_active:
                print("INFO: Closing message spoken â€” ending interview in 3s")
                await asyncio.sleep(3)
                await self.end_interview()
                return

            # Legacy wrap_up_mode path (20-min timer fallback)
            if self.wrap_up_mode and self.interview_active and not is_closing:
                print("INFO: Wrap-up mode active â€” saying closing message")
                await asyncio.sleep(1.0)
                closing = sanitize_text(generate_closing())
                await self._record_transcript("bot", closing)
                await self.safe_speak(closing)
                await asyncio.sleep(3)
                await self.end_interview()
                return

            self._log_metrics_snapshot()
            self._save_session_state()

        except asyncio.CancelledError:
            print("DEBUG: process_speech cancelled")
            return
        finally:
            self.processing_speech = False
            if self.pending_response_task and self.pending_response_task.done():
                self.pending_response_task = None
            self.awaiting_bot_response = False

    # CONNECT 

    async def connect(self):
        token = (
            AccessToken(API_KEY, API_SECRET)
            .with_identity(self.identity)
            .with_grants(VideoGrants(room_join=True, room=self.room_name))
            .to_jwt()
        )

        self.room = rtc.Room()

        @self.room.on("track_subscribed")
        def on_track(track, *_):
            if isinstance(track, rtc.RemoteAudioTrack):
                if self.audio_task and not self.audio_task.done():
                    print("INFO: Cancelling old audio task before starting new one")
                    self.audio_task.cancel()

                if not self.interview_started:
                    asyncio.create_task(self.start_interview())

                self.audio_task = asyncio.create_task(self.handle_audio(track))

        @self.room.on("participant_connected")
        def on_participant_connected(participant):
            if not participant.identity.startswith("bot-"):
                self.candidate_identity = participant.identity
                print(f"INFO: Candidate connected: {participant.identity}")

        @self.room.on("participant_disconnected")
        def on_left(participant):
            if not participant.identity.startswith("bot-"):
                asyncio.create_task(self.handle_disconnect(participant))

        await self.room.connect(LIVEKIT_URL, token)
        print(f"INFO: Bot connected to room: {self.room_name}")

        # If candidate was already in the room before the bot joined,
        # participant_connected never fires for them. Scan existing participants now.
        for p in self.room.remote_participants.values():
            if not p.identity.startswith("bot-"):
                self.candidate_identity = p.identity
                print(f"INFO: Found existing candidate: {p.identity}")

    # DISCONNECT 

    async def _on_candidate_rejoin(self):
        print("INFO: Candidate rejoined â€” resetting speaking state and resuming")

        self.is_speaking             = False
        self.interrupt_tts_requested = False
        self.last_bot_speech_end_time = time.time()

        if self.disconnect_wait_task and not self.disconnect_wait_task.done():
            self.disconnect_wait_task.cancel()

        session_data = self.session_manager.load_session()
        if session_data and session_data.get("is_paused"):
            self._restore_session_state(session_data)
            self.session_manager.mark_active()

        await asyncio.sleep(2.5)

        rejoin_msg = "Welcome back â€” let's continue where we left off."
        await self._record_transcript("bot", rejoin_msg)
        await self.safe_speak(rejoin_msg)
        if self.last_question_text:
            await asyncio.sleep(0.8)
            await self.safe_speak(self.last_question_text)

        self._reset_inactivity_timer()

    async def handle_disconnect(self, participant):
        print(f"INFO: Candidate disconnected: {participant.identity}")
        self._save_session_state()
        self.session_manager.mark_paused()
        print("INFO: Waiting 90 seconds for reconnection...")
        self.disconnect_wait_task = asyncio.create_task(self._wait_for_reconnect())

    async def _wait_for_reconnect(self):
        try:
            await asyncio.sleep(90)
            print("INFO: Reconnection timeout â€” ending interview")
            await self.end_interview()
        except asyncio.CancelledError:
            print("INFO: Candidate reconnected â€” continuing interview")

    # INTERVIEW FLOW 

    async def start_interview(self):
        if self.interview_started:
            return
        self.interview_started = True

        session_data = self.session_manager.load_session()
        if session_data and session_data.get("is_paused"):
            print("INFO: Restoring paused session")
            self._restore_session_state(session_data)
            self.session_manager.mark_active()
            if self.disconnect_wait_task:
                self.disconnect_wait_task.cancel()
            await asyncio.sleep(2.0)
            rejoin_msg = "Welcome back â€” let's continue where we left off."
            await self._record_transcript("bot", rejoin_msg)
            await self.safe_speak(rejoin_msg)
            if self.last_question_text:
                await asyncio.sleep(1.0)
                await self.safe_speak(self.last_question_text)
            self.camera_enforcer.start_monitoring()
            self._reset_inactivity_timer()
            return

        # NEW SESSION - Start immediately
        print("INFO: Starting interview immediately")
        
        # Recording strategy:
        # 1) LiveKit egress is primary (frontend controls start/stop).
        # 2) Browser recording is frontend fallback when egress is unavailable.
        # 3) Bot-side WAV is backup.
        try:
            self.bot_recorder.start()
        except Exception as e:
            print(f"WARNING: Failed to start bot-side recorder: {e}")

        # Welcome + recording notice (before interview starts) 
        welcome_msg = (
            "Hi, thanks for joining today! Just to let you know, "
            "this interview is being recorded for evaluation purposes. "
            "Let's get started."
        )
        await self._record_transcript("bot", welcome_msg)
        await self.safe_speak(welcome_msg)
        await asyncio.sleep(0.6)

        # Greeting / first question 
        greeting = sanitize_text(generate_greeting(self.interview_state))
        # Use tuple format to match add_turn() and get_recent_candidate_context()
        self.interview_state.conversation_history.append(("interviewer", greeting))
        self.last_question_text = greeting
        await self._record_transcript("bot", greeting)
        await self.safe_speak(greeting)

        # Start camera monitoring after greeting
        self.camera_enforcer.start_monitoring()
        self._reset_inactivity_timer()

        self.start_time = time.time()
        self._save_session_state()
        asyncio.create_task(self.interview_timer())

    async def interview_timer(self):
        # Wait 20 minutes before entering wrap-up mode
        await asyncio.sleep(20 * 60)
        if not self.interview_active:
            return
        
        print("INFO: 20 minutes reached â€” entering wrap-up mode")
        self.wrap_up_mode = True
        # The closing message will be said naturally after the next Q&A exchange

    async def end_interview(self):
        if not self.interview_active:
            return
        self.interview_active = False
        self._cancel_pending_response()
        if self.inactivity_timer_task:
            self.inactivity_timer_task.cancel()

        self.camera_enforcer.stop_monitoring()

        # Stop all recorders
        try:
            self.bot_recorder.stop()
        except Exception:
            pass
        try:
            await self.recording_manager.stop_recording()
        except Exception:
            pass

        self._save_session_state()
        await asyncio.sleep(2)
        try:
            await self.room.disconnect()
        except Exception:
            pass
        print("INFO: Interview ended, bot disconnected")

    async def run(self):
        await self.connect()
        while self.interview_active:
            await asyncio.sleep(1)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--room",       required=True)
    parser.add_argument("--resume",     default="")
    parser.add_argument("--jd",         default="")
    parser.add_argument("--openers",    default="")
    parser.add_argument("--session-id", default=None)
    args = parser.parse_args()

    print("=" * 60)
    print("AI INTERVIEW BOT - STARTING")
    print(f"Room:   {args.room}")
    print(f"Resume: {'Yes' if args.resume else 'No'}")
    print(f"JD:     {'Yes' if args.jd else 'No'}")
    if args.session_id:
        print(f"Session: {args.session_id}")
    print("=" * 60)

    bot = InterviewBot(args.room, args.resume, args.jd, args.session_id)
    await bot.run()

    print("=" * 60)
    print("BOT SHUTDOWN COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())





