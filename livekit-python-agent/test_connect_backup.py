import asyncio
import sys
import numpy as np

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from livekit import rtc
from livekit.api import AccessToken, VideoGrants

from stt_riva import transcribe_audio
from llm_brain import ask_llm
from tts_riva import speak_text

# =========================
# CONFIG
# =========================
LIVEKIT_URL = "ws://localhost:7880"

API_KEY = "devkey"
API_SECRET = "secret"

ROOM_NAME = "sanity-room"
IDENTITY = "python-bot"

SAMPLE_RATE = 48000

# =========================
# AUDIO HANDLER
# =========================
async def handle_audio(track: rtc.RemoteAudioTrack, room):

    print("🎧 Listening...")

    stream = rtc.AudioStream(track)

    speech_buffer = []
    silence_frames = 0

    SILENCE_THRESHOLD = 300
    SILENCE_LIMIT = 25           # ~0.8s silence
    MAX_SECONDS = 5.0            # HARD FLUSH (CRITICAL)
    MAX_SAMPLES = int(SAMPLE_RATE * MAX_SECONDS)

    async for event in stream:
        samples = np.frombuffer(event.frame.data, dtype=np.int16)

        # -------- AGC --------
        peak = np.max(np.abs(samples)) + 1
        samples = (samples * (30000 / peak)).astype(np.int16)

        energy = np.mean(np.abs(samples))

        if energy > SILENCE_THRESHOLD:
            silence_frames = 0
            speech_buffer.extend(samples.astype(np.float32) / 32768.0)
        else:
            silence_frames += 1

        #  HARD TIMEOUT FLUSH (YOU WERE MISSING THIS)
        if len(speech_buffer) >= MAX_SAMPLES:
            await process_speech(speech_buffer, room)
            speech_buffer.clear()
            silence_frames = 0

        #  SILENCE FLUSH
        elif silence_frames >= SILENCE_LIMIT and speech_buffer:
            await process_speech(speech_buffer, room)
            speech_buffer.clear()
            silence_frames = 0


# =========================
# PROCESS SPEECH
# =========================
async def process_speech(buffer, room):

    text = transcribe_audio(buffer)

    if not text:
        return

    print("📝 Candidate:", text)

    reply = ask_llm(text)

    if reply:
        print("🤖 Bot:", reply)
        await speak_text(room, reply)


# =========================
# MAIN
# =========================
async def main():

    token = (
        AccessToken(API_KEY, API_SECRET)
        .with_identity(IDENTITY)
        .with_grants(VideoGrants(room_join=True, room=ROOM_NAME))
        .to_jwt()
    )

    room = rtc.Room()

    @room.on("track_subscribed")
    def on_track(track, pub, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            asyncio.create_task(handle_audio(track, room))

    print("🔌 Connecting...")
    await room.connect(LIVEKIT_URL, token)

    print("✅ Bot connected")

    await speak_text(
        room,
        "Hello. I am your AI interviewer. Please introduce yourself."
    )

    while True:
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
