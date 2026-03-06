"""
Interview Safety Guards
Handles edge cases: silence, short answers, repetition, rambling
"""

import time
from difflib import SequenceMatcher
from typing import Optional


class SafetyGuards:
    def __init__(self):
        self.last_candidate_text = ""
        self.last_candidate_time = 0.0
        self.current_turn_start = 0.0
        self.silence_warning_given = False
        self.question_repeated = False
    
    def reset_turn(self):
        """Reset turn tracking"""
        self.current_turn_start = time.time()
        self.silence_warning_given = False
        self.question_repeated = False
    
    def check_silence_duration(self, last_speech_time: float) -> Optional[str]:
        """
        Check if candidate has been silent too long
        Returns: prompt to say, or None
        """
        if last_speech_time == 0:
            return None
        
        silence_duration = time.time() - last_speech_time
        
        # 8 seconds: gentle prompt
        if silence_duration > 8.0 and not self.silence_warning_given:
            self.silence_warning_given = True
            return "Take your time — would you like me to repeat the question?"
        
        # 20 seconds: repeat question
        if silence_duration > 20.0 and not self.question_repeated:
            self.question_repeated = True
            return "REPEAT_LAST_QUESTION"
        
        # 45 seconds: pause interview
        if silence_duration > 45.0:
            return "PAUSE_INTERVIEW"
        
        return None
    
    def is_short_answer(self, text: str) -> bool:
        """Check if answer is too short"""
        words = text.split()
        word_count = len(words)
        
        # Less than 4 words
        if word_count < 4:
            return True
        
        # Only yes/no variants
        yes_no_words = {"yes", "no", "yeah", "nope", "yep", "nah", "okay", "ok"}
        if word_count <= 2 and all(w.lower() in yes_no_words for w in words):
            return True
        
        return False
    
    def get_short_answer_prompt(self) -> str:
        """Get prompt for short answer"""
        return "Could you elaborate a bit on that?"
    
    def is_repetition(self, text: str) -> bool:
        """Check if text is repetition of previous answer"""
        if not self.last_candidate_text:
            return False
        
        # Calculate similarity
        similarity = SequenceMatcher(None, text.lower(), self.last_candidate_text.lower()).ratio()
        
        # 85% similarity threshold
        if similarity > 0.85:
            print(f"DEBUG: Repetition detected (similarity={similarity:.2f})")
            return True
        
        # Check repeated token ratio
        words_current = set(text.lower().split())
        words_previous = set(self.last_candidate_text.lower().split())
        
        if len(words_current) > 0:
            overlap = len(words_current & words_previous) / len(words_current)
            if overlap > 0.40:
                print(f"DEBUG: Repetition detected (token overlap={overlap:.2f})")
                return True
        
        return False
    
    def update_last_text(self, text: str):
        """Update last candidate text"""
        self.last_candidate_text = text
        self.last_candidate_time = time.time()
    
    def is_rambling(self, speech_duration: float) -> bool:
        """Check if candidate is rambling (speaking too long)"""
        return speech_duration > 90.0
    
    def get_rambling_interrupt(self) -> str:
        """Get polite interruption for rambling"""
        return "That's helpful — focusing on your role specifically, what did you implement?"
    
    def is_low_content(self, text: str) -> bool:
        """Check if transcription has very low content"""
        # Remove common filler words
        filler_words = {"uh", "um", "hmm", "mm", "ah", "er", "like", "you", "know"}
        words = [w.lower() for w in text.split() if w.lower() not in filler_words]
        
        # Less than 3 valid words
        if len(words) < 3:
            print(f"DEBUG: Low content detected ({len(words)} valid words)")
            return True
        
        return False
    
    def get_low_content_prompt(self) -> str:
        """Get prompt for low content"""
        return "I may have misheard — could you repeat that?"
