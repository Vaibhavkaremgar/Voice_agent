"""
Conversation Timing Module
Manages thought state and pause detection for natural conversation flow

✅ FIXED: Removed 6-word minimum requirement
"""

import re
import time

ENDING_WORDS = [
    "so", "therefore", "finally", "overall", "that's why",
    "that is why", "which reduced", "which improved", "which increased"
]

class ThoughtState:
    def __init__(self):
        self.last_text = ""
        self.last_update_time = time.time()
        self.is_complete = False

    def update(self, text: str):
        text = text.strip().lower()
        if not text or text == self.last_text:
            return

        self.last_text = text
        self.last_update_time = time.time()
        self.is_complete = self._looks_complete(text)

    def _looks_complete(self, text: str) -> bool:
        """
        ✅ FIXED: Removed minimum word count requirement
        Now accepts all lengths and focuses on sentence-ending markers
        """
        # Check for sentence-ending punctuation
        if text.endswith((".", "!", "?")):
            return True

        # Check for conclusion words in the last part of the text
        for w in ENDING_WORDS:
            if w in text[-40:]:
                return True

        return False

    def ready_to_reply(self, silence_ms: float) -> bool:
        """
        Determine if enough silence has passed to consider the thought complete
        """
        if self.is_complete and silence_ms > 800:
            return True
        if silence_ms > 2500:
            return True
        return False