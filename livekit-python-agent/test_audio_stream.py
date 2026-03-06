import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from livekit import rtc
from livekit.api import AccessToken, VideoGrants


LIVEKIT_URL = "ws://localhost:7880"
API_KEY = "devkey"
API_SECRET = "secret"

ROOM_NAME = "sanity-room"
IDENTITY = "python-test"


async def handle_audio(track: rtc.RemoteAudioTrack):
    print("🎧 Audio stream started")

    stream = rtc.AudioStream(track)

    async for event in stream:
        frame = event.frame
        print(f"📦 frame received | samples={len(frame.data)}")


async def main():
    token = (
        AccessToken(API_KEY, API_SECRET)
        .with_identity(IDENTITY)
        .with_grants(VideoGrants(room_join=True, room=ROOM_NAME, can_subscribe=True))
        .to_jwt()
    )

    room = rtc.Room()

    await room.connect(LIVEKIT_URL, token)
    print("✅ Connected")


    @room.on("track_subscribed")
    def on_track_subscribed(track, pub, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            asyncio.create_task(handle_audio(track))


    await asyncio.Event().wait()


asyncio.run(main())
