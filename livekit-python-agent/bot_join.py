import asyncio
import time
import numpy as np

from livekit import rtc
from livekit.api import AccessToken, VideoGrants

from vad import is_speech
from stt import transcribe_audio


# ======================
# CONFIG
# ======================
LIVEKIT_URL = "ws://localhost:7880"
API_KEY = "devkey"
API_SECRET = "devsecretdevsecretdevsecretdevsecret"  # >= 32 chars

ROOM_NAME = "test-room"
BOT_IDENTITY = "bot-ai-interviewer"

SAMPLE_RATE = 48000
VAD_WINDOW_SECONDS = 1.0
SILENCE_TIMEOUT = 0.8

VAD_BUFFER_SIZE = int(SAMPLE_RATE * VAD_WINDOW_SECONDS)


# ======================
# AUDIO HANDLER
# ======================
async def handle_audio(track: rtc.RemoteAudioTrack):
    print("🎧 Audio track received")

    stream = rtc.AudioStream(track)

    full_answer = []
    vad_buffer = []

    speaking = False
    last_voice_time = None

    async for event in stream:
        frame = event.frame

        # Convert PCM16  float32
        samples = (
            np.frombuffer(frame.data, dtype=np.int16)
            .astype(np.float32) / 32768.0
        )

        # Rolling VAD buffer
        vad_buffer.extend(samples.tolist())
        if len(vad_buffer) > VAD_BUFFER_SIZE:
            vad_buffer = vad_buffer[-VAD_BUFFER_SIZE:]

        if is_speech(vad_buffer):
            if not speaking:
                print("🟢 Candidate started speaking")
                speaking = True

            last_voice_time = time.time()
            full_answer.extend(samples.tolist())

        else:
            if speaking and last_voice_time:
                if time.time() - last_voice_time > SILENCE_TIMEOUT:
                    duration = len(full_answer) / SAMPLE_RATE
                    print(f"🟡 Candidate stopped speaking ({duration:.2f}s)")
                    print("🧠 Transcribing answer...")

                    text = transcribe_audio(full_answer)
                    print(f"📝 Candidate said: {text}")

                    # Reset
                    full_answer.clear()
                    vad_buffer.clear()
                    speaking = False
                    last_voice_time = None


# ======================
# BOT MAIN
# ======================
async def main():
    print("🤖 Python bot connecting...")

    grants = VideoGrants(
        room_join=True,
        room=ROOM_NAME
    )

    token = (
        AccessToken(API_KEY, API_SECRET)
        .with_identity(BOT_IDENTITY)
        .with_name("AI Interviewer")
        .with_grants(grants)
        .to_jwt()
    )

    room = rtc.Room()

    @room.on("track_subscribed")
    def on_track_subscribed(track, publication, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            print(f"🎧 Subscribed to audio from {participant.identity}")
            asyncio.create_task(handle_audio(track))

    await room.connect(LIVEKIT_URL, token)

    print("🤖 Python bot connected & listening")

    while True:
        await asyncio.sleep(1)


# ======================
# ENTRY
# ======================
if __name__ == "__main__":
    asyncio.run(main())
