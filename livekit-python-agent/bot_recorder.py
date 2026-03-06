"""
Bot-Side Audio Recorder
Records audio streams locally (primary method)
Falls back to Egress if needed
"""

import wave
import asyncio
from pathlib import Path


class BotAudioRecorder:
    def __init__(self, room_name: str, recordings_dir: str = "recordings"):
        self.room_name = room_name
        self.recordings_dir = Path(recordings_dir)
        self.recordings_dir.mkdir(exist_ok=True, parents=True)
        
        self.audio_file = None
        self.is_recording = False
        self.filepath = self.recordings_dir / f"{room_name}_audio.wav"
        
    def start(self):
        """Start recording audio"""
        try:
            self.audio_file = wave.open(str(self.filepath), 'wb')
            self.audio_file.setnchannels(1)  # Mono
            self.audio_file.setsampwidth(2)  # 16-bit
            self.audio_file.setframerate(48000)  # 48kHz
            self.is_recording = True
            print(f"✅ Bot-side recording started: {self.filepath}")
            return True
        except Exception as e:
            print(f"ERROR: Failed to start bot-side recording: {e}")
            return False
    
    def write_audio(self, audio_data: bytes):
        """Write audio chunk to file"""
        if self.is_recording and self.audio_file:
            try:
                self.audio_file.writeframes(audio_data)
            except Exception as e:
                print(f"ERROR: Failed to write audio: {e}")
    
    def stop(self):
        """Stop recording and close file"""
        if self.audio_file:
            try:
                self.audio_file.close()
                self.is_recording = False
                print(f"✅ Bot-side recording saved: {self.filepath}")
            except Exception as e:
                print(f"ERROR: Failed to close recording: {e}")
