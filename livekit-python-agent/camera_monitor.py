"""
Camera Enforcer
Warns at 3 camera-off intervals and ends the interview if still off.
"""

import asyncio
import time
from livekit import rtc


class CameraEnforcer:
    WARNING_INTERVAL_SECONDS = 15
    WARNINGS_BEFORE_TERMINATE = 3

    def __init__(self, bot):
        self.bot = bot
        self.camera_on = True
        self.monitor_task = None
        self._started = False
        self._event_queue = None
        self._off_enforcement_task = None
        self._off_interval_count = 0

    # Public API
    def start(self):
        if self._started:
            return
        self._started = True
        self._event_queue = asyncio.Queue()

        @self.bot.room.on("track_muted")
        def _on_muted(pub, participant):
            self._on_track_event(pub, participant, muted=True)

        @self.bot.room.on("track_unmuted")
        def _on_unmuted(pub, participant):
            self._on_track_event(pub, participant, muted=False)

        @self.bot.room.on("track_published")
        def _on_published(pub, participant):
            if self._is_candidate_video(pub, participant) and pub.muted:
                self._queue_event("camera_off")

        self.monitor_task = asyncio.create_task(self._monitor())
        print("INFO: Camera monitoring started (event-driven)")

        # Catch already-published muted video track.
        if self.bot.room and self.bot.candidate_identity:
            for participant in self.bot.room.remote_participants.values():
                if participant.identity != self.bot.candidate_identity:
                    continue
                for pub in participant.track_publications.values():
                    if pub.kind == rtc.TrackKind.KIND_VIDEO and pub.muted:
                        self._queue_event("camera_off")

    def stop(self):
        if self.monitor_task:
            self.monitor_task.cancel()
            self.monitor_task = None
        self._stop_off_enforcement()

    # Aliases used by test_connect.py
    def start_monitoring(self):
        self.start()

    def stop_monitoring(self):
        self.stop()

    # Event helpers
    def _is_candidate_video(self, pub, participant) -> bool:
        if not self.bot.candidate_identity:
            return False
        if not hasattr(participant, "identity"):
            return False
        if not hasattr(pub, "kind"):
            return False
        if participant.identity != self.bot.candidate_identity:
            return False
        return pub.kind == rtc.TrackKind.KIND_VIDEO

    def _queue_event(self, event: str):
        if self._event_queue:
            try:
                self._event_queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def _on_track_event(self, pub, participant, muted: bool):
        # LiveKit callback arg order may vary by SDK/runtime; normalize safely.
        publication = pub
        remote_participant = participant

        if hasattr(pub, "identity") and not hasattr(participant, "identity"):
            remote_participant = pub
            publication = participant

        if not self._is_candidate_video(publication, remote_participant):
            return
        self._queue_event("camera_off" if muted else "camera_on")

    async def _warn(self, message: str):
        print(f"CAMERA WARNING: {message}")

        # If bot is speaking, interrupt immediately and cancel pending response.
        if self.bot.is_speaking:
            self.bot.interrupt_tts_requested = True
            if hasattr(self.bot, "_cancel_pending_response"):
                self.bot._cancel_pending_response()
            await asyncio.sleep(0.5)

        # Wait for bot speech to fully stop.
        wait_bot = 0.0
        while self.bot.is_speaking and wait_bot < 3.0:
            await asyncio.sleep(0.1)
            wait_bot += 0.1

        # Wait for candidate to finish current utterance to avoid overlap.
        wait_candidate = 0.0
        while self.bot.interview_active and wait_candidate < 8.0:
            if time.time() - self.bot.last_candidate_voice_activity >= 0.9:
                break
            await asyncio.sleep(0.15)
            wait_candidate += 0.15

        try:
            # Serialize warning through the SAME speech lock as normal bot speech.
            from tts_sarvam import speak_text
            async with self.bot.speaking_lock:
                if not self.bot.interview_active:
                    return
                await speak_text(
                    self.bot.room,
                    message,
                    speaking_callback=self.bot.set_speaking_state,
                    should_stop_callback=self.bot.should_stop_tts,
                )
        except Exception as e:
            print(f"ERROR: warning speak failed: {e}")

    # Interval enforcement
    def _start_off_enforcement(self):
        if self._off_enforcement_task and not self._off_enforcement_task.done():
            return
        self._off_interval_count = 0
        self._off_enforcement_task = asyncio.create_task(self._enforce_camera_on())

    def _stop_off_enforcement(self):
        if self._off_enforcement_task and not self._off_enforcement_task.done():
            self._off_enforcement_task.cancel()
        self._off_enforcement_task = None
        self._off_interval_count = 0

    async def _enforce_camera_on(self):
        try:
            # Timed sequence while camera remains OFF:
            # 15s -> warning 1, 30s -> warning 2, 45s -> warning 3, 60s -> terminate.
            while self.bot.interview_active and not self.camera_on:
                await asyncio.sleep(self.WARNING_INTERVAL_SECONDS)
                if not self.bot.interview_active or self.camera_on:
                    return

                self._off_interval_count += 1
                print(
                    f"WARNING: Camera still OFF "
                    f"(interval {self._off_interval_count})"
                )

                if self._off_interval_count == 1:
                    await self._warn("Please turn on your camera to continue the interview.")
                elif self._off_interval_count == 2:
                    await self._warn("Second warning: this is a video interview. Please enable your camera now.")
                elif self._off_interval_count == 3:
                    await self._warn("Final warning: please turn on your camera immediately.")
                else:
                    await self._warn(
                        "Your camera has remained off too long. The interview is being ended now."
                    )
                    await asyncio.sleep(1.0)
                    await self.bot.end_interview()
                    return
        except asyncio.CancelledError:
            pass

    async def _monitor(self):
        try:
            # Let greeting finish before enforcing.
            await asyncio.sleep(15)
            print("INFO: Camera enforcement now active")

            await self._snapshot_check()

            while self.bot.interview_active:
                try:
                    event = await asyncio.wait_for(self._event_queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    await self._snapshot_check()
                    continue

                if event == "camera_off" and self.camera_on:
                    self.camera_on = False
                    self._start_off_enforcement()
                elif event == "camera_on" and not self.camera_on:
                    self.camera_on = True
                    self._stop_off_enforcement()
                    print("INFO: Camera turned back ON")

        except asyncio.CancelledError:
            print("INFO: Camera monitoring stopped")
        except Exception as e:
            print(f"ERROR: Camera monitor crashed: {e}")
            import traceback
            traceback.print_exc()

    async def _snapshot_check(self):
        if not self.bot.room or not self.bot.candidate_identity:
            return
        for participant in self.bot.room.remote_participants.values():
            if participant.identity != self.bot.candidate_identity:
                continue
            for pub in participant.track_publications.values():
                if pub.kind != rtc.TrackKind.KIND_VIDEO:
                    continue
                if pub.muted and self.camera_on:
                    self.camera_on = False
                    self._start_off_enforcement()
                elif not pub.muted and not self.camera_on:
                    self.camera_on = True
                    self._stop_off_enforcement()
                    print("INFO: Snapshot: camera is ON")
