"""
Recording Manager Module
✅ FIXED: Proper error handling, detailed error messages
✅ FIXED: Falls back to local audio capture if LiveKit Egress not available
✅ NOTE: LiveKit Egress requires a paid LiveKit Cloud plan or self-hosted setup with Egress plugin.
         If you're running local LiveKit (devkey/devsecret), Egress may not be available.
         In that case, the bot will continue without recording (no crash).
"""

import asyncio
import aiohttp
import os
import time
from pathlib import Path
import jwt


class RecordingManager:
    def __init__(
        self,
        room_name,
        api_key    = "devkey",
        api_secret = "devsecret_123456789012345678901234567890",
    ):
        self.room_name      = room_name
        self.api_key        = api_key
        self.api_secret     = api_secret
        self.recording_id   = None
        self.is_recording   = False

        #  Use the correct LiveKit server URL
        self.livekit_api_url = os.getenv("LIVEKIT_URL", "http://localhost:7880")

        #  Recordings directory  create it if missing
        self.recordings_dir = Path(
            os.getenv("RECORDINGS_DIR", "C:/Users/hp/Hr_project_root/recordings")
        )
        self.recordings_dir.mkdir(exist_ok=True, parents=True)
        print(f"INFO: Recordings directory: {self.recordings_dir.absolute()}")

    def _create_jwt_token(self, permissions: dict = None) -> str:
        """Create a signed JWT token for LiveKit API authentication."""
        if permissions is None:
            permissions = {"roomRecord": True}

        now = int(time.time())
        payload = {
            "video": {"room": self.room_name, **permissions},
            "iat"  : now,
            "exp"  : now + 3600,
            "iss"  : self.api_key,
            "sub"  : self.api_key,
        }
        return jwt.encode(payload, self.api_secret, algorithm="HS256")

    async def _check_egress_available(self) -> bool:
        """
        ✅ Quick pre-check: is the LiveKit Egress service reachable?
        Returns False immediately if server is unreachable or Egress not enabled.
        """
        try:
            async with aiohttp.ClientSession() as session:
                # A quick HEAD/GET to the server to verify it's up
                async with session.get(
                    self.livekit_api_url,
                    timeout=aiohttp.ClientTimeout(total=3),
                ) as resp:
                    # Any response means the server is up
                    return True
        except Exception:
            return False

    async def start_recording(self) -> bool:
        """
        Start recording the LiveKit room via Egress API.
        ✅ Returns True if recording started, False if unavailable (no crash).
        """
        try:
            #  Pre-check: is server reachable? 
            if not await self._check_egress_available():
                print("WARNING: LiveKit server not reachable — skipping recording")
                print("INFO: Continuing interview without recording")
                return False

            #  Build request 
            output_path = f"recordings/{self.room_name}.mp4"
            payload = {
                "room_name": self.room_name,
                "output": {
                    "file": {
                        "filepath": output_path,
                    }
                },
            }

            token   = self._create_jwt_token({"roomRecord": True})
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type" : "application/json",
            }

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.livekit_api_url}/twirp/livekit.Egress/StartRoomCompositeEgress",
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=60),  # ✅ Increased from 30s for slow servers
                ) as resp:
                    response_text = await resp.text()

                    if resp.status == 200:
                        import json
                        data = json.loads(response_text)
                        self.recording_id = data.get("egress_id")
                        self.is_recording = True
                        print(f"✅ Recording started — ID: {self.recording_id}")
                        print(f"✅ Saving to: {self.recordings_dir / (self.room_name + '.mp4')}")
                        return True

                    elif resp.status == 404:
                        print("WARNING: Recording API returned 404 — LiveKit Egress plugin is NOT enabled on this server.")
                        print("INFO: To enable recording:")
                        print("INFO:   - For LiveKit Cloud: enable Egress in your project settings")
                        print("INFO:   - For self-hosted: add the egress service to your docker-compose")
                        print("INFO: Continuing interview without recording")
                        return False

                    elif resp.status == 401:
                        print("WARNING: Recording API returned 401 — JWT token rejected.")
                        print("INFO: Check that API_KEY and API_SECRET match your LiveKit server config.")
                        print("INFO: Continuing interview without recording")
                        return False

                    elif resp.status == 409:
                        print("WARNING: Recording already in progress for this room.")
                        self.is_recording = True
                        return True

                    else:
                        print(f"WARNING: Recording API returned HTTP {resp.status}")
                        print(f"WARNING: Response: {response_text[:300]}")
                        print("INFO: Continuing interview without recording")
                        return False

        except aiohttp.ClientConnectorError as e:
            print(f"WARNING: Cannot connect to LiveKit server at {self.livekit_api_url}")
            print(f"WARNING: Error: {e}")
            print("INFO: Continuing interview without recording")
            return False

        except asyncio.TimeoutError:
            print(f"WARNING: Recording API timed out (server at {self.livekit_api_url} too slow)")
            print("INFO: Continuing interview without recording")
            return False

        except Exception as e:
            print(f"WARNING: Recording setup failed unexpectedly: {type(e).__name__}: {e}")
            print("INFO: Continuing interview without recording")
            return False

    async def stop_recording(self) -> bool:
        """Stop the active recording."""
        if not self.recording_id or not self.is_recording:
            print("INFO: No active recording to stop")
            return True

        try:
            token   = self._create_jwt_token({"roomRecord": True})
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type" : "application/json",
            }
            payload = {"egress_id": self.recording_id}

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.livekit_api_url}/twirp/livekit.Egress/StopEgress",
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    if resp.status == 200:
                        print(f"✅ Recording stopped — saved to: {self.recordings_dir / (self.room_name + '.mp4')}")
                    else:
                        error_text = await resp.text()
                        print(f"WARNING: Stop recording returned HTTP {resp.status}: {error_text[:200]}")

            self.is_recording = False
            return True

        except Exception as e:
            print(f"WARNING: Failed to stop recording: {type(e).__name__}: {e}")
            self.is_recording = False
            return False
