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


async def main():
    token = (
        AccessToken(API_KEY, API_SECRET)
        .with_identity(IDENTITY)
        .with_grants(
            VideoGrants(
                room_join=True,
                room=ROOM_NAME,
                can_subscribe=True
            )
        )
        .to_jwt()
    )

    room = rtc.Room()

    print("🔌 Connecting...")
    await room.connect(LIVEKIT_URL, token)
    print("✅ Connected")


    @room.on("track_subscribed")
    def on_track_subscribed(track, publication, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            print(f"🎧 Subscribed to audio from {participant.identity}")


    while True:
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
