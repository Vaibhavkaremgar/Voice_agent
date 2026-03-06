import asyncio
import base64
import io
import json
import os
import time
import wave

import numpy as np
import requests
from livekit import rtc

# ==========================
# CONFIG
# ==========================
SARVAM_TTS_ENDPOINT = "https://api.sarvam.ai/text-to-speech"
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
SARVAM_TTS_LANGUAGE = os.getenv("SARVAM_TTS_LANGUAGE", "en-IN")
SARVAM_TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "vidya")  # Valid Sarvam female Indian voice
TTS_GAIN = float(os.getenv("SARVAM_TTS_GAIN", "1.0"))  # Reduced from 1.12

SAMPLE_RATE = 48000
CHANNELS = 1
FRAME_MS = 20  # 20ms frames (LiveKit safe)
SAMPLES_PER_FRAME = int(SAMPLE_RATE * FRAME_MS / 1000)
TTS_TIMEOUT_SECONDS = 15
MAX_TTS_RETRIES = 2
TTS_RETRY_BASE_SECONDS = 0.5

# LiveKit audio objects (singleton per bot)
source = None
track = None

#  Camera warning lock 
# Created lazily on first use to avoid "no running event loop" on Windows.
_warn_lock: asyncio.Lock = None

def _get_warn_lock() -> asyncio.Lock:
    """Return the warn lock, creating it lazily inside the running event loop."""
    global _warn_lock
    if _warn_lock is None:
        _warn_lock = asyncio.Lock()
    return _warn_lock

TTS_METRICS = {
    "calls": 0,
    "success": 0,
    "fail": 0,
    "retries": 0,
}


# ==========================
# WAV -> PCM
# ==========================
def wav_to_pcm(wav_data: bytes) -> np.ndarray:
    """
    Convert WAV bytes to PCM int16 numpy array
    """
    try:
        with wave.open(io.BytesIO(wav_data), "rb") as wav_file:
            if wav_file.getsampwidth() != 2:
                raise ValueError("Expected 16-bit PCM WAV")

            channels = wav_file.getnchannels()
            if channels not in (1, 2):
                raise ValueError(f"Unsupported WAV channel count: {channels}")

            pcm_bytes = wav_file.readframes(wav_file.getnframes())
            sample_rate = wav_file.getframerate()

        audio = np.frombuffer(pcm_bytes, dtype=np.int16)
        
        # Convert stereo to mono if needed
        if channels == 2:
            audio = audio.reshape(-1, 2).mean(axis=1).astype(np.int16)

        # Resample if needed
        if sample_rate != SAMPLE_RATE:
            print(f"🔊 Resampling TTS audio from {sample_rate}Hz to {SAMPLE_RATE}Hz")
            ratio = SAMPLE_RATE / sample_rate
            new_len = int(len(audio) * ratio)
            audio = np.interp(
                np.linspace(0, len(audio), new_len, endpoint=False),
                np.arange(len(audio)),
                audio,
            ).astype(np.int16)

        # Apply gain if configured
        if TTS_GAIN != 1.0:
            boosted = (audio.astype(np.float32) * TTS_GAIN).clip(-32768, 32767)
            audio = boosted.astype(np.int16)

        return audio
    except Exception as e:
        print(f"❌ WAV decoding error: {e}")
        raise


# ==========================
# SPEAK TEXT
# ==========================
async def speak_text(room, text, speaking_callback=None, should_stop_callback=None):
    """
    Convert text -> speech (Sarvam) -> PCM -> LiveKit playback
    
    Args:
        room: LiveKit room object
        text: Text to speak
        speaking_callback: Function to call with True/False for speaking state
        should_stop_callback: Function that returns True if should interrupt
    """
    global source, track

    if not text or not text.strip():
        print("⚠️ TTS: Empty text provided")
        return

    # Clean text
    text = text.strip()
    print(f"🔊 Bot speaking: {text}")

    if speaking_callback:
        speaking_callback(True)

    try:
        if not SARVAM_API_KEY:
            print("❌ ERROR: SARVAM_API_KEY is not set for TTS")
            if speaking_callback:
                speaking_callback(False)
            return

        # --------------------------
        # Create LiveKit audio track
        # --------------------------
        if source is None:
            print("🎙️ Creating new audio source and track")
            source = rtc.AudioSource(SAMPLE_RATE, CHANNELS)
            track = rtc.LocalAudioTrack.create_audio_track("bot-voice", source)
            
            options = rtc.TrackPublishOptions()
            options.source = rtc.TrackSource.SOURCE_MICROPHONE
            
            publication = await room.local_participant.publish_track(track, options)
            print(f"✅ Track published - sid={publication.sid}")
            
            # Ensure track is unmuted
            if publication.muted:
                await publication.set_muted(False)
                print("🔓 Track was muted, unmuted it")
            
            await asyncio.sleep(0.5)  # Allow SFU negotiation

        # --------------------------
        # Call Sarvam TTS API
        # --------------------------
        headers = {
            "api-subscription-key": SARVAM_API_KEY,
            "Content-Type": "application/json",
        }

        # Try different payload formats in order of preference
        payloads = [
            # Format 1: With speaker
            {
                "inputs": [text],
                "target_language_code": SARVAM_TTS_LANGUAGE,
                "speaker": SARVAM_TTS_SPEAKER,
            },
            # Format 2: Without speaker (fallback)
            {
                "inputs": [text],
                "target_language_code": SARVAM_TTS_LANGUAGE,
            },
            # Format 3: Minimal (last resort)
            {
                "inputs": [text],
                "target_language_code": "en-IN",
            },
        ]

        TTS_METRICS["calls"] += 1
        response = None
        latency = 0.0
        last_err = ""

        # Try each payload format
        for payload_idx, payload in enumerate(payloads, start=1):
            print(f"🔄 TTS attempt {payload_idx}/{len(payloads)}: {payload}")
            
            # Retry logic for each payload
            for attempt in range(1, MAX_TTS_RETRIES + 1):
                start = time.time()
                try:
                    response = await asyncio.to_thread(
                        requests.post,
                        SARVAM_TTS_ENDPOINT,
                        json=payload,
                        headers=headers,
                        timeout=TTS_TIMEOUT_SECONDS,
                    )
                    latency = time.time() - start

                    if response.status_code == 200:
                        print(f"✅ TTS API success (latency: {latency:.2f}s)")
                        break  # Success!

                    # Log error details
                    last_err = f"HTTP {response.status_code}"
                    print(f"⚠️ TTS attempt {attempt}/{MAX_TTS_RETRIES} failed: {last_err}")
                    
                    if response.status_code == 400:
                        error_body = response.text[:300]
                        print(f"❌ TTS 400 error details: {error_body}")
                        break  # Don't retry 400 errors
                    
                    if response.status_code == 401 or response.status_code == 403:
                        print(f"❌ TTS authentication error - check API key")
                        break  # Don't retry auth errors
                    
                    # Retry on 429 (rate limit) or 5xx (server error)
                    retryable = response.status_code >= 500 or response.status_code == 429
                    if not retryable or attempt == MAX_TTS_RETRIES:
                        break
                        
                except requests.Timeout:
                    latency = time.time() - start
                    last_err = "timeout"
                    print(f"⏱️ TTS attempt {attempt}/{MAX_TTS_RETRIES} timeout")
                    if attempt == MAX_TTS_RETRIES:
                        break
                        
                except Exception as e:
                    latency = time.time() - start
                    last_err = f"exception: {e}"
                    print(f"❌ TTS attempt {attempt}/{MAX_TTS_RETRIES} error: {e}")
                    if attempt == MAX_TTS_RETRIES:
                        break

                TTS_METRICS["retries"] += 1
                await asyncio.sleep(TTS_RETRY_BASE_SECONDS * (2 ** (attempt - 1)))
            
            # If successful with this payload, break
            if response and response.status_code == 200:
                break

        # Check if we got a successful response
        if not response or response.status_code != 200:
            TTS_METRICS["fail"] += 1
            print(f"❌ TTS failed after all attempts: {last_err}")
            if speaking_callback:
                speaking_callback(False)
            return

        # --------------------------
        # Extract audio from response
        # --------------------------
        try:
            result = response.json()
            print(f"📦 TTS response keys: {list(result.keys())}")
            
            audio_b64 = None
            
            # Try different response formats
            if isinstance(result.get("audios"), list) and result["audios"]:
                audio_b64 = result["audios"][0]
                print("✅ Found audio in 'audios' array")
            elif result.get("audio"):
                audio_b64 = result["audio"]
                print("✅ Found audio in 'audio' field")
            elif result.get("speech"):
                audio_b64 = result["speech"]
                print("✅ Found audio in 'speech' field")
            
            if not audio_b64:
                TTS_METRICS["fail"] += 1
                print(f"❌ No audio data in response. Keys: {list(result.keys())}")
                print(f"Response sample: {str(result)[:200]}")
                if speaking_callback:
                    speaking_callback(False)
                return

        except json.JSONDecodeError as e:
            TTS_METRICS["fail"] += 1
            print(f"❌ Failed to parse TTS JSON response: {e}")
            print(f"Response text: {response.text[:200]}")
            if speaking_callback:
                speaking_callback(False)
            return

        # --------------------------
        # Decode and process audio
        # --------------------------
        try:
            wav_bytes = base64.b64decode(audio_b64)
            print(f"📁 Decoded WAV size: {len(wav_bytes)} bytes")
            
            pcm_audio = wav_to_pcm(wav_bytes)
            print(f"🎵 PCM audio: {len(pcm_audio)} samples")
            
        except Exception as e:
            TTS_METRICS["fail"] += 1
            print(f"❌ Failed to decode/process audio: {e}")
            if speaking_callback:
                speaking_callback(False)
            return

        # --------------------------
        # Stream PCM to LiveKit
        # --------------------------
        total_samples = len(pcm_audio)
        duration_sec = total_samples / SAMPLE_RATE
        print(f"🎶 Streaming {total_samples} samples ({duration_sec:.2f}s) to LiveKit")
        
        idx = 0
        interrupted = False
        frames_sent = 0

        while idx < total_samples:
            # Check for interruption
            if should_stop_callback and should_stop_callback():
                print("🛑 TTS interrupted by candidate speech")
                interrupted = True
                break

            # Get next chunk
            chunk = pcm_audio[idx : idx + SAMPLES_PER_FRAME]
            idx += SAMPLES_PER_FRAME

            # Create audio frame
            frame = rtc.AudioFrame(
                data=chunk.tobytes(),
                sample_rate=SAMPLE_RATE,
                num_channels=CHANNELS,
                samples_per_channel=len(chunk),
            )
            
            # Send to LiveKit
            await source.capture_frame(frame)
            frames_sent += 1
            
            # Wait for next frame (20ms)
            await asyncio.sleep(FRAME_MS / 1000.0)

        # Small pause after completion (if not interrupted)
        if not interrupted:
            await asyncio.sleep(0.2)

        TTS_METRICS["success"] += 1
        print(f"✅ TTS complete: sent {frames_sent} frames (interrupted={interrupted})")
        print(
            f"📊 TTS stats: calls={TTS_METRICS['calls']} success={TTS_METRICS['success']} "
            f"fail={TTS_METRICS['fail']} retries={TTS_METRICS['retries']}"
        )
        
    except Exception as e:
        TTS_METRICS["fail"] += 1
        print(f"❌ TTS playback exception: {e}")
        import traceback
        traceback.print_exc()
        
    finally:
        if speaking_callback:
            speaking_callback(False)
        print("🏁 Bot finished speaking")


# ==========================
# WARN SPEAK (Camera / Policy warnings)
# ==========================
async def warn_speak(room, text: str):
    """
    Play a camera/policy warning INDEPENDENTLY of the main TTS pipeline.

    WHY THIS EXISTS:
    - speak_text() is called inside bot's speaking_lock -> camera _warn()
      calling speak_text() would deadlock waiting for the lock.
    - speak_text() also resets interrupt_tts_requested via speaking_callback,
      which races with the interrupt that _warn() just requested.
    - This function uses the SAME shared audio source (so it plays through
      the already-published LiveKit track), but:
        * acquires _warn_lock (not speaking_lock) -> no deadlock
        * does NOT call speaking_callback -> no state race
        * does NOT check should_stop_callback -> warning always plays fully
    """
    global source

    if not text or not text.strip():
        return

    print(f"WARN_SPEAK: {text}")

    async with _get_warn_lock():
        # source is set the first time speak_text() runs (during greeting).
        if source is None:
            print("WARN_SPEAK: audio source not ready yet — skipping")
            return

        headers = {
            "api-subscription-key": SARVAM_API_KEY,
            "Content-Type": "application/json",
        }
        payload = {
            "inputs": [text.strip()],
            "target_language_code": SARVAM_TTS_LANGUAGE,
            "speaker": SARVAM_TTS_SPEAKER,
        }

        try:
            print("WARN_SPEAK: calling TTS API...")
            response = await asyncio.to_thread(
                requests.post,
                SARVAM_TTS_ENDPOINT,
                json=payload,
                headers=headers,
                timeout=TTS_TIMEOUT_SECONDS,
            )
        except Exception as e:
            print(f"WARN_SPEAK: TTS API error: {e}")
            return

        if response.status_code != 200:
            print(f"WARN_SPEAK: TTS API HTTP {response.status_code}: {response.text[:200]}")
            return

        try:
            result = response.json()
            audio_b64 = None
            if isinstance(result.get("audios"), list) and result["audios"]:
                audio_b64 = result["audios"][0]
            elif result.get("audio"):
                audio_b64 = result["audio"]
            elif result.get("speech"):
                audio_b64 = result["speech"]

            if not audio_b64:
                print(f"WARN_SPEAK: no audio in response")
                return

            wav_bytes = base64.b64decode(audio_b64)
            pcm_audio = wav_to_pcm(wav_bytes)
            print(f"WARN_SPEAK: streaming {len(pcm_audio)} samples")

        except Exception as e:
            print(f"WARN_SPEAK: audio decode error: {e}")
            return

        idx = 0
        frames_sent = 0
        while idx < len(pcm_audio):
            chunk = pcm_audio[idx: idx + SAMPLES_PER_FRAME]
            idx += SAMPLES_PER_FRAME
            frame = rtc.AudioFrame(
                data=chunk.tobytes(),
                sample_rate=SAMPLE_RATE,
                num_channels=CHANNELS,
                samples_per_channel=len(chunk),
            )
            try:
                await source.capture_frame(frame)
            except Exception as e:
                print(f"WARN_SPEAK: frame error: {e}")
                break
            frames_sent += 1
            await asyncio.sleep(FRAME_MS / 1000.0)

        print(f"WARN_SPEAK: done — {frames_sent} frames sent")
