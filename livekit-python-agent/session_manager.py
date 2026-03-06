import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any


SESSION_DIR = Path("sessions")
SESSION_DIR.mkdir(exist_ok=True)


class SessionManager:
    def __init__(self, room_name: str, session_id: Optional[str] = None):
        self.room_name = room_name
        self.session_id = session_id or str(uuid.uuid4())
        self.session_file = SESSION_DIR / f"{self.session_id}.json"
        self.last_question = ""
        self.is_paused = False
        
    def save_session(self, bot_state: Dict[str, Any]) -> None:
        """Save current interview state to disk"""
        start_time = bot_state.get("start_time")
        elapsed_time = time.time() - start_time if start_time else 0.0
        
        session_data = {
            "session_id": self.session_id,
            "room_name": self.room_name,
            "transcript": bot_state.get("transcript", []),
            "current_competency_idx": bot_state.get("current_competency_idx", 0),
            "last_question": self.last_question,
            "start_time": start_time,
            "elapsed_time": elapsed_time,
            "is_paused": self.is_paused,
            "interview_state_data": bot_state.get("interview_state_data", {}),
            "saved_at": datetime.now().isoformat(),
        }
        
        with open(self.session_file, "w") as f:
            json.dump(session_data, f, indent=2)
        print(f"INFO: Session saved: {self.session_id}")
    
    def load_session(self) -> Optional[Dict[str, Any]]:
        """Load session from disk if exists"""
        if not self.session_file.exists():
            return None
        
        try:
            with open(self.session_file, "r") as f:
                data = json.load(f)
            print(f"INFO: Session loaded: {self.session_id}")
            return data
        except Exception as e:
            print(f"ERROR: Failed to load session: {e}")
            return None
    
    def session_exists(self) -> bool:
        """Check if session file exists"""
        return self.session_file.exists()
    
    def mark_paused(self) -> None:
        """Mark session as paused"""
        self.is_paused = True
    
    def mark_active(self) -> None:
        """Mark session as active"""
        self.is_paused = False
    
    def delete_session(self) -> None:
        """Delete session file"""
        if self.session_file.exists():
            self.session_file.unlink()
            print(f"INFO: Session deleted: {self.session_id}")


def serialize_interview_state(interview_state) -> Dict[str, Any]:
    """Serialize InterviewState to JSON-compatible dict"""
    return {
        "resume_text": interview_state.resume_text,
        "jd_text": interview_state.jd_text,
        "current_competency_idx": interview_state.current_competency_idx,
        "conversation_history": interview_state.conversation_history,
        "competencies": [
            {
                "name": c.name,
                "keywords": c.keywords,
                "depth_stage": c.depth_stage.value,
                "turns_spent": c.turns_spent,
                "is_complete": c.is_complete,
                "evidence": {
                    "project_name": c.evidence.project_name,
                    "specific_action": c.evidence.specific_action,
                    "constraint": c.evidence.constraint,
                    "metric": c.evidence.metric,
                    "outcome": c.evidence.outcome,
                    "decision_rationale": c.evidence.decision_rationale,
                    "alternative_considered": c.evidence.alternative_considered,
                    "ownership_level": c.evidence.ownership_level,
                }
            }
            for c in interview_state.competencies
        ],
    }


def deserialize_interview_state(data: Dict[str, Any], InterviewState, Competency, Evidence, DepthStage):
    """Restore InterviewState from serialized data"""
    from llm_brain import InterviewState as IS, Competency as Comp, Evidence as Ev, DepthStage as DS

    state = IS(resume_text=data["resume_text"], jd_text=data["jd_text"])
    state.current_competency_idx = data["current_competency_idx"]
    state.conversation_history = data["conversation_history"]

    state.competencies = []
    for c_data in data["competencies"]:
        ev_data = c_data.get("evidence", {})
        ev = Ev(
            project_name           = ev_data.get("project_name"),
            specific_action        = ev_data.get("specific_action"),
            constraint             = ev_data.get("constraint"),
            metric                 = ev_data.get("metric"),
            outcome                = ev_data.get("outcome"),
            decision_rationale     = ev_data.get("decision_rationale"),
            alternative_considered = ev_data.get("alternative_considered"),
            ownership_level        = ev_data.get("ownership_level"),
        )
        comp = Comp(
            name        = c_data["name"],
            keywords    = c_data.get("keywords", []),
            depth_stage = DS(c_data["depth_stage"]),
            evidence    = ev,
            turns_spent = c_data.get("turns_spent", 0),
            # is_complete is a @property  do NOT pass it as a constructor arg
        )
        state.competencies.append(comp)

    return state
