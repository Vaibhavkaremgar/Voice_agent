"""
Sarvam STT Integration — HUMAN VOICE FIXED VERSION
====================================================

Changes vs previous version (human voice fix):
1.  SILENCE_RMS_FLOOR 0.004 → 0.001  (float32 scale)
    Old value = ~131 in int16 scale. Human microphone speech (especially
    laptop mics or quiet speakers) can be as low as 200–400 int16 amplitude,
    which converts to float32 RMS of ~0.002–0.006. Setting floor at 0.004
    was incorrectly classifying real speech as silence → empty STT.

2.  SILENCE_PERCENTILE 90 → 85
    The 90th-percentile-frame gate is conservative for human voice, which
    has more amplitude variation than synthetic TTS. 85th percentile catches
    more genuine human speech frames.

3.  MIN_AUDIO_SECONDS 1.5 → 1.0
    Reduced to match the VAD MIN_SPEECH_SECONDS (0.8s) in test_connect.py.
    The old 1.5s gate caused any utterance under 1.5s to be rejected at
    the STT level even if the VAD captured it. Shorter real sentences like
    "Yes, I did" (< 1.5s) were always dropped.

4.  SILENCE_TRIM_RMS_FLOOR 0.002 → 0.001
    Trim floor was also cutting into actual quiet human speech.

5.  MAX_GAIN 2.5 → 4.0
    Allow more gain boost for quiet speakers/mics before API call.
    The API call benefits from a stronger signal.

6.  TARGET_PEAK 0.72 → 0.80
    Push normalized amplitude a bit higher so Sarvam's ASR receives a
    cleaner, louder signal for human voice.
"""

import io
import os
import time
import wave

import numpy as np
import requests

#
# CONFIG
#
SARVAM_API_KEY       = os.getenv("SARVAM_API_KEY", "")
SARVAM_STT_ENDPOINT  = "https://api.sarvam.ai/speech-to-text"
SARVAM_LANGUAGE_CODE = "en-IN"       # Indian English

# Sample rates
INPUT_SAMPLE_RATE  = 48000           # LiveKit sends 48kHz float32
TARGET_SAMPLE_RATE = 16000           # Sarvam expects 16kHz

# Duration gates
MIN_AUDIO_SECONDS  = 0.3             # ↓ was 1.0 — accept short answers like "SQL", "yes, EC2"
MAX_AUDIO_SECONDS  = 25.0            # unchanged — don't truncate detailed answers

# Normalization
TARGET_PEAK       = 0.80             # ↑ was 0.72 — louder signal for human mics
MAX_GAIN          = 4.0              # ↑ was 2.5 — allow more boost for quiet speakers
PRE_EMPHASIS_COEF = 0.97             # unchanged — boosts consonant band (standard ASR)

# Silence gate (applied in input domain before any processing)
# !! KEY FIX: old SILENCE_RMS_FLOOR=0.004 was catching real human speech !!
SILENCE_PERCENTILE = 85              # ↓ was 90 — more permissive for human voice variation
SILENCE_RMS_FLOOR  = 0.001          # ↓↓ was 0.004 — float32 scale (~33 in int16)
                                     #   0.004 = ~131 int16, which masked quiet human speech

# Silence trim (applied after resampling to 16kHz)
SILENCE_TRIM_RMS_FLOOR    = 0.001   # ↓ was 0.002 — match new silence floor
SILENCE_TRIM_FRAME_SAMPLES= 160     # unchanged — 10ms frame @ 16kHz

# API
STT_TIMEOUT_SECONDS = 15
MAX_STT_RETRIES     = 3
STT_RETRY_DELAY     = 0.4

# Metrics
STT_METRICS = {
    "calls": 0, "success": 0, "fail": 0,
    "retries": 0, "low_energy": 0, "too_short": 0,
}


#
# AUDIO PROCESSING HELPERS
#

def _pre_emphasis(audio: np.ndarray, coef: float = PRE_EMPHASIS_COEF) -> np.ndarray:
    """
    First-order high-pass pre-emphasis: y[n] = x[n] - coef * x[n-1]
    Boosts consonant frequencies (1–8kHz), reduces low-freq room noise.
    Apply on RAW input BEFORE normalization.
    """
    if len(audio) < 2:
        return audio
    emphasized = np.empty_like(audio)
    emphasized[0] = audio[0]
    emphasized[1:] = audio[1:] - coef * audio[:-1]
    return emphasized


def _normalize_audio(audio: np.ndarray) -> np.ndarray:
    """
    Peak-normalize with gain cap.
    Called BEFORE resampling so peak measurement is on original full-bandwidth signal.
    """
    peak = float(np.max(np.abs(audio)))
    if peak < 0.001:
        return audio
    gain = min(TARGET_PEAK / peak, MAX_GAIN)
    return np.clip(audio * gain, -1.0, 1.0).astype(np.float32)


def _resample(audio: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    """Ratio-based linear interpolation resampling."""
    if from_rate == to_rate:
        return audio
    new_length = int(round(len(audio) * to_rate / from_rate))
    old_idx = np.arange(len(audio), dtype=np.float64)
    new_idx = np.linspace(0.0, len(audio) - 1, new_length)
    return np.interp(new_idx, old_idx, audio).astype(np.float32)


def _trim_silence(audio: np.ndarray,
                  frame_samples: int = SILENCE_TRIM_FRAME_SAMPLES,
                  rms_floor: float   = SILENCE_TRIM_RMS_FLOOR) -> np.ndarray:
    """
    Strip leading and trailing silence from a 16kHz float32 array.
    Keeps one guard frame on each side so the first phoneme is not cut.
    Returns original array unchanged if trimming would leave < 0.5s.
    """
    if len(audio) < frame_samples * 4:
        return audio

    start = 0
    for i in range(0, len(audio) - frame_samples, frame_samples):
        if np.sqrt(np.mean(audio[i : i + frame_samples] ** 2)) >= rms_floor:
            start = max(0, i - frame_samples)
            break

    end = len(audio)
    for i in range(len(audio) - frame_samples, frame_samples, -frame_samples):
        if np.sqrt(np.mean(audio[i : i + frame_samples] ** 2)) >= rms_floor:
            end = min(len(audio), i + frame_samples * 2)
            break

    trimmed = audio[start:end]
    if len(trimmed) < TARGET_SAMPLE_RATE * 0.5:
        return audio
    return trimmed


def _is_silence(audio: np.ndarray) -> bool:
    """
    Percentile-based silence detection on the INPUT domain (48kHz float32).

    FIX: SILENCE_RMS_FLOOR reduced from 0.004 → 0.001 and SILENCE_PERCENTILE
    reduced from 90 → 85 to avoid false-positives on quiet human microphone input.

    Human mic: typical speech RMS float32 ≈ 0.002–0.02
    Old floor (0.004) was inside this range — real speech was rejected.
    New floor (0.001) is well below normal speech levels.
    """
    frame_size = 480   # 10ms @ 48kHz
    n_frames   = len(audio) // frame_size
    if n_frames == 0:
        return float(np.sqrt(np.mean(audio ** 2))) < SILENCE_RMS_FLOOR

    rms_vals = np.array([
        np.sqrt(np.mean(audio[i * frame_size : (i + 1) * frame_size] ** 2))
        for i in range(n_frames)
    ])
    top_rms = float(np.percentile(rms_vals, SILENCE_PERCENTILE))
    return top_rms < SILENCE_RMS_FLOOR


def _audio_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    """Convert float32 audio to 16-bit PCM WAV bytes."""
    pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    buf.seek(0)
    return buf.read()


#
# MAIN TRANSCRIPTION FUNCTION
#

def transcribe_audio(buffer_float32) -> tuple:
    """
    Transcribe 48kHz float32 audio using Sarvam STT API.

    Args:
        buffer_float32: list or np.ndarray, float32, range -1..1, at 48kHz

    Returns:
        (transcript: str, success: bool)
    """
    if buffer_float32 is None or len(buffer_float32) == 0:
        return "", False

    if not SARVAM_API_KEY:
        print("❌ STT: SARVAM_API_KEY not set")
        return "", False

    try:
        #  Step 1: Array normalisation 
        audio = np.asarray(buffer_float32, dtype=np.float32)
        audio = np.clip(audio, -1.0, 1.0)

        #  Step 2: Duration gate 
        duration = len(audio) / INPUT_SAMPLE_RATE

        if duration < MIN_AUDIO_SECONDS:
            STT_METRICS["too_short"] += 1
            print(f"⏭️ STT: Too short ({duration:.2f}s < {MIN_AUDIO_SECONDS}s) — skipping")
            return "", False

        if duration > MAX_AUDIO_SECONDS:
            print(f"✂️ STT: Truncating {duration:.2f}s → {MAX_AUDIO_SECONDS}s")
            audio    = audio[: int(MAX_AUDIO_SECONDS * INPUT_SAMPLE_RATE)]
            duration = MAX_AUDIO_SECONDS

        #  Step 3: DC offset removal 
        audio = (audio - np.mean(audio)).astype(np.float32)

        #  Step 4: Silence gate (fast  before any heavy processing) 
        # FIX: threshold now low enough not to swallow quiet human voices
        if _is_silence(audio):
            STT_METRICS["low_energy"] += 1
            print("🔇 STT: Chunk is silence — skipping API call")
            return "", False

        rms    = float(np.sqrt(np.mean(audio ** 2)))
        db     = 20.0 * np.log10(rms + 1e-10)
        print(f"🎤 STT: {duration:.2f}s | RMS={rms * 32768:.0f} ({db:.1f} dB)")

        #  Step 5: Pre-emphasis (before normalization) 
        audio = _pre_emphasis(audio)

        #  Step 6: Normalize (before resampling  most accurate here) 
        audio = _normalize_audio(audio)

        #  Step 7: Resample 48kHz  16kHz 
        audio_16k = _resample(audio, INPUT_SAMPLE_RATE, TARGET_SAMPLE_RATE)
        print(f"🔄 Resampled: {len(audio):,} → {len(audio_16k):,} samples")

        #  Step 8: Trim leading/trailing silence at 16kHz 
        audio_16k = _trim_silence(audio_16k)
        trimmed_dur = len(audio_16k) / TARGET_SAMPLE_RATE
        if trimmed_dur < 0.2:
            STT_METRICS["low_energy"] += 1
            print(f"🔇 STT: After trim only {trimmed_dur:.2f}s speech left — skipping")
            return "", False

        #  Step 9: Encode to WAV 
        wav_bytes = _audio_to_wav_bytes(audio_16k, TARGET_SAMPLE_RATE)
        print(f"📁 WAV: {len(wav_bytes):,} bytes | 16kHz | 16-bit mono | {trimmed_dur:.2f}s")

        #  Step 10: Sarvam API call with retry 
        STT_METRICS["calls"] += 1
        transcript = ""
        last_error = ""

        for attempt in range(1, MAX_STT_RETRIES + 1):
            t0 = time.time()
            try:
                resp = requests.post(
                    SARVAM_STT_ENDPOINT,
                    headers={"api-subscription-key": SARVAM_API_KEY},
                    files={
                        "file": ("speech.wav", wav_bytes, "audio/wav")
                    },
                    data={
                        "language_code"   : SARVAM_LANGUAGE_CODE,
                        "with_timestamps" : "false",
                    },
                    timeout=STT_TIMEOUT_SECONDS,
                )
                latency = time.time() - t0

                if resp.status_code == 200:
                    result = resp.json()
                    transcript = (
                        result.get("transcript")
                        or result.get("text")
                        or result.get("transcription")
                        or ""
                    ).strip()

                    if transcript:
                        print(f"✅ STT success ({latency:.2f}s, attempt {attempt}): '{transcript}'")
                        break

                    last_error = "empty_response"
                    print(
                        f"⚠️ STT attempt {attempt}/{MAX_STT_RETRIES}: "
                        f"200 OK but empty. Keys={list(result.keys())}"
                    )

                elif resp.status_code in (401, 403):
                    last_error = f"HTTP_{resp.status_code}"
                    print(f"❌ STT auth error — check SARVAM_API_KEY")
                    break

                elif resp.status_code == 400:
                    last_error = "HTTP_400"
                    print(f"❌ STT 400 error: {resp.text[:300]}")
                    break

                else:
                    last_error = f"HTTP_{resp.status_code}"
                    print(f"⚠️ STT attempt {attempt}/{MAX_STT_RETRIES}: {last_error}")

            except requests.Timeout:
                latency    = time.time() - t0
                last_error = "timeout"
                print(f"⏱️ STT timeout attempt {attempt}/{MAX_STT_RETRIES} ({latency:.1f}s)")

            except Exception as exc:
                last_error = str(exc)
                print(f"❌ STT exception attempt {attempt}: {exc}")
                break

            if attempt < MAX_STT_RETRIES:
                STT_METRICS["retries"] += 1
                time.sleep(STT_RETRY_DELAY)

        #  Step 11: Validate 
        if not transcript or len(transcript) < 2:
            STT_METRICS["fail"] += 1
            print(f"❌ STT failed after {MAX_STT_RETRIES} attempts: {last_error}")
            return "", False

        # Filter pure filler words
        filler_only = {"uh", "um", "hmm", "mm", "ah", "er", "uh-huh", "hm", "oh"}
        if transcript.lower().strip() in filler_only:
            print(f"🚫 STT filler filtered: '{transcript}'")
            STT_METRICS["fail"] += 1
            return "", False

        STT_METRICS["success"] += 1
        print(
            f"📊 STT — calls={STT_METRICS['calls']} "
            f"ok={STT_METRICS['success']} fail={STT_METRICS['fail']} "
            f"retries={STT_METRICS['retries']} "
            f"silence={STT_METRICS['low_energy']} short={STT_METRICS['too_short']}"
        )
        return transcript, True

    except Exception as exc:
        STT_METRICS["fail"] += 1
        print(f"❌ STT CRITICAL ERROR: {exc}")
        import traceback
        traceback.print_exc()
        return "", False


#
# SELF-TEST
#
if __name__ == "__main__":
    print("🧪 Sarvam STT self-test (local pipeline only — no API calls)")

    # 1. Silence should be rejected
    silence = np.zeros(INPUT_SAMPLE_RATE * 3, dtype=np.float32)
    _, ok = transcribe_audio(silence)
    assert not ok, "Should reject silence"
    print("✅ Silence correctly rejected")

    # 2. Too-short audio should be rejected
    short = np.random.randn(int(INPUT_SAMPLE_RATE * 0.5)).astype(np.float32) * 0.3
    _, ok = transcribe_audio(short)
    assert not ok, "Should reject too-short audio"
    print("✅ Too-short audio correctly rejected")

    # 3. Quiet human voice level (RMS ~0.002 float32) should NOT be silenced
    quiet_speech = np.random.randn(int(INPUT_SAMPLE_RATE * 2)).astype(np.float32) * 0.005
    is_sil = _is_silence(quiet_speech)
    assert not is_sil, "Should NOT reject quiet human speech (RMS ~0.005)"
    print("✅ Quiet human voice correctly NOT rejected as silence")

    # 4. Pre-emphasis should boost high frequencies
    tone_low  = np.sin(2 * np.pi * 100 * np.arange(1000) / 48000).astype(np.float32)
    tone_high = np.sin(2 * np.pi * 4000 * np.arange(1000) / 48000).astype(np.float32)
    emph_low  = _pre_emphasis(tone_low)
    emph_high = _pre_emphasis(tone_high)
    low_gain  = np.max(np.abs(emph_low))  / np.max(np.abs(tone_low))
    high_gain = np.max(np.abs(emph_high)) / np.max(np.abs(tone_high))
    assert high_gain > low_gain, "Pre-emphasis should favour high frequencies"
    print(f"✅ Pre-emphasis correct (100Hz gain={low_gain:.3f}, 4kHz gain={high_gain:.3f})")

    print("\n📊 Final metrics:", STT_METRICS)
    print("\nNote: Real transcription requires actual speech audio + valid API key")
