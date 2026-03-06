import asyncio
import os
import random
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple
from datetime import datetime

#
# CONFIG
#

#  OLLAMA MODELS - Self-hosted, private, unlimited (in priority order)
OLLAMA_MODEL_1         = "qwen2.5:0.5b"           # Primary - Fastest
OLLAMA_MODEL_2         = "qwen2.5:1.5b"           # Fallback 1 - Better quality
OLLAMA_MODEL_3         = "tinyllama"              # Fallback 2 - Alternative small model
OLLAMA_HOST            = "http://localhost:11434" # Default Ollama server

#  GROQ is final fallback (extremely fast, free tier)
GROQ_API_KEY           = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL             = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

MAX_WORDS              = 25
TURNS_PER_COMPETENCY   = 10
MAX_LLM_RETRIES        = 2
LLM_TIMEOUT_SECONDS    = 8
MAX_CLARIFICATION_ATTEMPTS = 3  # NEW: For error recovery

# Used when competencies are not provided by upstream systems.
PREDEFINED_OPENING_QUESTIONS = [
    "Can you introduce yourself and summarize your recent experience?",
    "Which project best reflects your strengths, and what was your role in it?",
    "What was the hardest technical challenge you solved, and how did you approach it?",
    "What measurable impact did your work create for users or the business?",
    "Why are you interested in this role, and what value will you bring?",
]

#
# LAYER 1: INTENT CLASSIFICATION & SENTIMENT DETECTION
#

class UserIntent(Enum):
    """Enhanced intent classification"""
    FACTUAL_ANSWER = "factual_answer"       # User providing technical details
    CREATIVE_TASK = "creative_task"         # User asking for design/architecture
    CLARIFICATION_NEEDED = "needs_clarification"  # Vague response
    REDIRECT = "redirect"                    # User wants to change topic
    COMPLAINT = "complaint"                  # User frustrated
    CONFIRMATION = "confirmation"            # User agreeing/confirming
    QUESTION = "question"                    # User asking a question back

class Sentiment(Enum):
    """Sentiment analysis results"""
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    FRUSTRATED = "frustrated"
    CONFUSED = "confused"

def detect_sentiment(text: str) -> Sentiment:
    """Detect user sentiment using keyword analysis"""
    text_lower = text.lower()
    
    # Frustrated indicators
    frustrated_keywords = ['dont know', "don't know", 'not sure', 'confused', 
                          'understand', 'what do you mean', 'i said', 
                          'already told', 'keep asking', 'same thing']
    if any(keyword in text_lower for keyword in frustrated_keywords):
        return Sentiment.FRUSTRATED
    
    # Confused indicators
    confused_keywords = ['what', 'which', 'how', 'unclear', 'not following']
    if any(text_lower.startswith(keyword) for keyword in confused_keywords):
        return Sentiment.CONFUSED
    
    # Positive indicators
    positive_keywords = ['great', 'good', 'excellent', 'successfully', 'achieved', 
                        'improved', 'increased', 'optimized']
    if any(keyword in text_lower for keyword in positive_keywords):
        return Sentiment.POSITIVE
    
    # Negative indicators
    negative_keywords = ['failed', 'struggled', 'difficult', 'problem', 
                        'issue', 'challenge', 'unfortunately']
    if any(keyword in text_lower for keyword in negative_keywords):
        return Sentiment.NEGATIVE
    
    return Sentiment.NEUTRAL

def classify_intent(text: str, sentiment: Sentiment) -> UserIntent:
    """Enhanced intent classification with sentiment awareness"""
    text_lower = text.lower()
    
    # Check for questions
    if text_lower.startswith(('what', 'why', 'how', 'when', 'where', 'which', 'who')):
        return UserIntent.QUESTION
    
    # Check for redirect requests
    redirect_patterns = ['next topic', 'move on', 'something else', 'skip this', 'different question']
    if any(pattern in text_lower for pattern in redirect_patterns):
        return UserIntent.REDIRECT
    
    # Check for complaints
    if sentiment == Sentiment.FRUSTRATED:
        return UserIntent.COMPLAINT
    
    # Check for confirmation
    confirmation_patterns = ['^yes', '^yeah', '^correct', '^exactly', '^right', '^sure']
    if any(re.search(pattern, text_lower) for pattern in confirmation_patterns):
        return UserIntent.CONFIRMATION
    
    # Check if vague/needs clarification
    vague_indicators = ['maybe', 'kind of', 'sort of', 'i think', 'probably', 
                       'not sure', 'dont know', "don't know"]
    if any(indicator in text_lower for indicator in vague_indicators) and len(text.split()) < 15:
        return UserIntent.CLARIFICATION_NEEDED
    
    # Check for creative/design requests
    creative_keywords = ['design', 'architecture', 'approach', 'strategy', 
                        'build', 'create', 'implement']
    if any(keyword in text_lower for keyword in creative_keywords):
        return UserIntent.CREATIVE_TASK
    
    # Default to factual answer
    return UserIntent.FACTUAL_ANSWER

#
# LAYER 2: CHAIN-OF-THOUGHT (CoT) REASONING ENGINE
#

@dataclass
class ReasoningStep:
    """Represents one step in the reasoning process"""
    observation: str
    analysis: str
    conclusion: str
    confidence: float  # 0.0 to 1.0

@dataclass
class ChainOfThought:
    """Container for multi-step reasoning"""
    steps: List[ReasoningStep] = field(default_factory=list)
    final_decision: str = ""
    overall_confidence: float = 0.0
    
    def add_step(self, observation: str, analysis: str, conclusion: str, confidence: float):
        self.steps.append(ReasoningStep(observation, analysis, conclusion, confidence))
    
    def calculate_overall_confidence(self):
        if not self.steps:
            self.overall_confidence = 0.0
            return
        self.overall_confidence = sum(s.confidence for s in self.steps) / len(self.steps)

def reason_about_response(user_text: str, comp: "Competency", state: "InterviewState") -> ChainOfThought:
    """
    Use Chain-of-Thought to analyze the candidate's response and decide next action.
    This replaces the simple quality assessment with structured reasoning.
    """
    cot = ChainOfThought()
    
    # Step 1: Analyze response completeness
    words = user_text.split()
    has_numbers = bool(re.search(r'\d+', user_text))
    has_technical_terms = len([w for w in words if len(w) > 10]) > 0
    
    if len(words) > 30 and (has_numbers or has_technical_terms):
        cot.add_step(
            observation=f"Response has {len(words)} words with specific details",
            analysis="Candidate is providing concrete information",
            conclusion="Response appears complete",
            confidence=0.8
        )
    else:
        cot.add_step(
            observation=f"Response has only {len(words)} words, limited details",
            analysis="Candidate might be being vague or doesn't have example",
            conclusion="Need to probe deeper",
            confidence=0.4
        )
    
    # Step 2: Check for evidence elements
    evidence_score = 0
    if comp.evidence.project_name:
        evidence_score += 1
    if comp.evidence.specific_action:
        evidence_score += 1
    if comp.evidence.constraint:
        evidence_score += 1
    if comp.evidence.metric:
        evidence_score += 1
    
    cot.add_step(
        observation=f"Found {evidence_score}/4 evidence elements",
        analysis=f"Current depth stage: {comp.depth_stage.value}",
        conclusion="Sufficient evidence" if evidence_score >= 2 else "Need more evidence",
        confidence=min(evidence_score / 4.0, 1.0)
    )
    
    # Step 3: Decide next action
    cot.calculate_overall_confidence()
    
    if cot.overall_confidence >= 0.6:
        cot.final_decision = "advance_stage"
    elif cot.overall_confidence >= 0.3:
        cot.final_decision = "probe_deeper"
    else:
        cot.final_decision = "provide_example"
    
    return cot

#
# LAYER 3: DYNAMIC MEMORY & CONTEXT MANAGEMENT
#

@dataclass
class TaskEntity:
    """Represents an entity in the current conversation context"""
    name: str
    entity_type: str  # 'project', 'tool', 'metric', 'challenge'
    mentions: int = 1
    last_mentioned: datetime = field(default_factory=datetime.now)
    related_facts: List[str] = field(default_factory=list)

@dataclass
class Scratchpad:
    """Working memory for current competency"""
    current_entities: Dict[str, TaskEntity] = field(default_factory=dict)
    key_points: List[str] = field(default_factory=list)
    unresolved_questions: List[str] = field(default_factory=list)
    
    def add_entity(self, name: str, entity_type: str, fact: str = ""):
        if name.lower() in self.current_entities:
            entity = self.current_entities[name.lower()]
            entity.mentions += 1
            entity.last_mentioned = datetime.now()
            if fact:
                entity.related_facts.append(fact)
        else:
            entity = TaskEntity(name=name, entity_type=entity_type)
            if fact:
                entity.related_facts.append(fact)
            self.current_entities[name.lower()] = entity
    
    def get_most_mentioned(self) -> Optional[TaskEntity]:
        if not self.current_entities:
            return None
        return max(self.current_entities.values(), key=lambda e: e.mentions)
    
    def clear(self):
        """Clear scratchpad for new competency"""
        self.current_entities.clear()
        self.key_points.clear()
        self.unresolved_questions.clear()

@dataclass
class TaskMemory:
    """Long-term memory tracking conversation trajectory"""
    conversation_path: List[str] = field(default_factory=list)  # Topics discussed
    interruptions: List[str] = field(default_factory=list)     # When user redirected
    recovery_points: List[str] = field(default_factory=list)   # Where we recovered from
    clarification_count: int = 0
    
    def add_topic(self, topic: str):
        self.conversation_path.append(f"{datetime.now().strftime('%H:%M:%S')} - {topic}")
    
    def add_interruption(self, reason: str):
        self.interruptions.append(f"{datetime.now().strftime('%H:%M:%S')} - {reason}")
    
    def can_resume(self) -> bool:
        """Check if we can resume after interruption"""
        return len(self.recovery_points) > 0

#
# LAYER 4: MULTI-TIER ERROR RECOVERY
#

@dataclass
class ErrorRecovery:
    """Manages progressive error recovery strategy"""
    clarification_attempts: int = 0
    educational_attempts: int = 0
    max_clarifications: int = MAX_CLARIFICATION_ATTEMPTS
    escalation_triggered: bool = False
    
    def should_clarify(self) -> bool:
        return self.clarification_attempts < self.max_clarifications
    
    def should_educate(self) -> bool:
        return self.clarification_attempts >= self.max_clarifications and self.educational_attempts < 2
    
    def should_escalate(self) -> bool:
        return (self.clarification_attempts >= self.max_clarifications and 
                self.educational_attempts >= 2 and 
                not self.escalation_triggered)

def get_clarification_prompt(comp: "Competency", attempt: int) -> str:
    """Generate clarification prompts with increasing specificity"""
    prompts = [
        f"Let me rephrase — for your {comp.name.replace('_', ' ')} experience, what specific project comes to mind?",
        f"I'd like a concrete example. Can you name one {comp.name.replace('_', ' ')} project you worked on and tell me what you did?",
        f"Let's try this: Pick your most recent {comp.name.replace('_', ' ')} project — what was it called and what was your role?"
    ]
    return prompts[min(attempt, len(prompts) - 1)]

def get_educational_response(comp: "Competency") -> str:
    """Provide example/menu to guide the candidate"""
    examples = {
        "backend_development": "For example, you might tell me about: a) an API you built, b) a database you optimized, or c) a microservice you designed. Which of these have you worked on?",
        "problem_solving": "I'm looking for something like: a) a production bug you fixed, b) a performance issue you solved, or c) a scaling challenge you tackled. Any of these ring a bell?",
        "teamwork": "Let's try: a) a project where you collaborated with frontend team, b) a code review that led to improvements, or c) mentoring a junior developer. Which scenario applies to you?"
    }
    return examples.get(comp.name, 
        f"Can you share either: a) a specific project where you used {comp.name.replace('_', ' ')}, or b) a problem you solved that required this skill?")

def get_escalation_message() -> str:
    """Message when AI needs to escalate to human"""
    return "I'm having trouble understanding your experience in this area. Let me connect you with our hiring manager who can better discuss this with you. One moment please."

#
# LAYER 5: OUTPUT GUARDRAILS & SANITIZATION
#

class OutputValidator:
    """Validates and sanitizes responses before sending to user"""
    
    @staticmethod
    def check_safety(text: str) -> Tuple[bool, str]:
        """Check for inappropriate content"""
        unsafe_patterns = [
            r'(password|credit card|ssn|social security)',
            r'(illegal|unethical|discriminat)',
            r'(personally identifiable|private information)'
        ]
        for pattern in unsafe_patterns:
            if re.search(pattern, text.lower()):
                return False, "Response contains potentially sensitive content"
        return True, ""
    
    @staticmethod
    def check_brand_voice(text: str) -> Tuple[bool, str]:
        """Ensure response maintains professional tone"""
        # Check for overly casual language
        too_casual = ['bro', 'dude', 'ya know', 'lol', 'haha', 'wtf']
        if any(word in text.lower() for word in too_casual):
            return False, "Response too casual"
        
        # Check for excessive length
        if len(text.split()) > MAX_WORDS + 10:
            return False, f"Response exceeds {MAX_WORDS} word limit"
        
        return True, ""
    
    @staticmethod
    def check_factual_accuracy(text: str, comp: "Competency", state: "InterviewState") -> Tuple[bool, str]:
        """
        Reject only clear hallucinations — LLM making up facts, inventing names,
        or going completely off-topic. Do NOT reject valid probing questions.

        A valid probing question about 'document upload', 'validation', 'team size',
        'tools used', 'security measures' etc. should always pass even if it doesn't
        contain a JD tech term or the competency name.
        """
        text_lower = text.lower()

        #  REJECT: LLM fabricated a specific named project/company not in evidence 
        # Only apply if evidence has a project name AND reply references a DIFFERENT one
        if comp.evidence.project_name:
            pn = comp.evidence.project_name.lower()
            # Look for quoted or Title-Cased proper nouns that don't match
            invented = re.findall(r'"([^"]+)"', text_lower)
            for inv in invented:
                if len(inv) > 3 and inv not in pn and inv not in (state.resume_text or "").lower():
                    return False, f"Fabricated project name: {inv!r}"

        #  REJECT: self-referential meta-talk (LLM talking about itself) 
        BAD = [
            r"\bas (an ai|an interviewer|a language model)\b",
            r"\bi('m| am) (not sure|unable|happy to help)\b",
            r"\bthank you for (sharing|the context|your answer)\b",
            r"\bgreat (answer|response|job|question)\b",
            r"\bexcellent (answer|response|point)\b",
            r"\bthey (mentioned|said|told)\b",   # LLM referring to candidate in 3rd person
            r"\bthe candidate\b",                 # LLM referring to candidate by role
        ]
        for pat in BAD:
            if re.search(pat, text_lower):
                return False, f"Self-referential/sycophantic reply: matched {pat!r}"

        # Everything else is acceptable
        return True, ""
    
    @staticmethod
    def sanitize(text: str, comp: "Competency", state: "InterviewState") -> str:
        """
        Final sanitization pass - ensure response is safe, on-brand, and accurate
        """
        # Run all checks
        safe, safety_msg = OutputValidator.check_safety(text)
        if not safe:
            print(f"WARNING: Safety check failed: {safety_msg}")
            return f"Got it. Let me ask about {comp.name.replace('_', ' ')} differently — what specific project from your resume involved this?"
        
        brand_ok, brand_msg = OutputValidator.check_brand_voice(text)
        if not brand_ok:
            print(f"WARNING: Brand voice check failed: {brand_msg}")
            # Truncate if too long
            if "exceeds" in brand_msg:
                words = text.split()
                text = ' '.join(words[:MAX_WORDS]) + "?"
            else:
                return f"Understood. About your {comp.name.replace('_', ' ')} experience — walk me through a specific example."
        
        accurate, accuracy_msg = OutputValidator.check_factual_accuracy(text, comp, state)
        if not accurate:
            print(f"WARNING: Accuracy check failed: {accuracy_msg}")
            # Only reject if it's genuinely long off-topic text (>30 words)
            # Short questions (<=20 words) are almost never truly off-topic  let them through
            if len(text.split()) > 20:
                return f"Got it. Coming back to your resume — which {comp.name.replace('_', ' ')} project should we discuss?"
        
        return text

#
# ORIGINAL COMPONENTS (with enhancements)
#

SYSTEM_PROMPT = """You are a senior technical interviewer conducting a structured job interview.

STRICT rules — follow ALL of them:
- Your ONLY job is to evaluate the candidate for the specific role in the Job Description.
- Every question MUST connect to the candidate's resume OR the job description. Nothing else.
- TOPIC GUARD: If the candidate talks about personal life, hobbies, or anything off-topic — acknowledge briefly ("I see.") then redirect. Example: "Got it. Back to your Python work — tell me about a specific project."
- Respond with ONE natural acknowledgement + ONE focused question. Nothing else.
- Probe for specifics: tools used, decisions made, results achieved, problems solved.
- Stay on the current competency until you have a concrete example. Then move on.
- Never ask the same question twice.
- CRITICAL: Keep your ENTIRE response under 20 words. Short. Natural. Conversational.
- NEVER use labels like "ACKNOWLEDGEMENT:", "FOLLOW-UP QUESTION:", "FOURTH QUESTION:", or any other structural label. Speak naturally like a human interviewer.
- Output ONLY your spoken words. No headers, no labels, no markdown.
"""

LISTENING_CUES = [
    "I see.", "Got it.", "That makes sense.", "Understood.", "Interesting.",
    "I hear you.", "Thanks, that helps.", "Right.", "Okay.", "Fair enough.", "Good to know.",
]

META_COMMENTARY_PATTERNS = [
    r"^(i'?m\s+)?(all\s+set|ready|good to go|here|listening)",
    r"^(let'?s\s+)?(continue|keep going|move (on|forward)|go ahead)",
    r"^(just\s+)?(let me know|ask me|go for it|fire away)",
    r"^(i'?ll?\s+)?(be\s+)?(precise|focused|ready|on point)",
    r"^(no\s+)?(need|worries|problem|that'?s\s+(fine|okay|clear|not necessary))",
    r"whatever you (want|need|ask)",
    r"^(sure|yep|yeah|okay|ok|of course)[,.]?\s*$",
    r"(ask (me )?(your )?next question|go ahead|fire away)",
    r"^(i'?m\s+)?(ready for|waiting for|here for)",
    r"nothing happened",
    r"(i'?ll stay focused|stay on target|keep it specific)",
]

OFF_TOPIC_PATTERNS = [
    r"(my (mom|dad|mother|father|sister|brother|wife|husband|son|daughter|family|parents|grandp))",
    r"(personal (life|issue|problem|reason|matter))",
    r"(health (issue|problem|concern))",
    r"(mental health|depression|anxiety|stress|burnout)",
    r"(relationship|divorce|marriage|wedding|baby|pregnant)",
    r"(hobby|hobbies|cricket|football|gaming|travelling|cooking|music|gym|fitness)",
    r"(financially|money problem|loan|debt|salary issue)",
    r"(i feel (sad|happy|nervous|scared|worried|excited about life))",
    r"(my (friend|neighbour|colleague told me|teacher said))",
]

def _is_off_topic(text: str) -> bool:
    lower = text.lower()
    for pattern in OFF_TOPIC_PATTERNS:
        if re.search(pattern, lower):
            return True
    return False

def _get_redirect(state: "InterviewState") -> str:
    comp = state.get_current_competency()
    if comp and comp.evidence.project_name:
        return f"Understood. Let's refocus — about your project {comp.evidence.project_name}, what was the biggest technical challenge you faced?"
    if comp and comp.evidence.specific_action:
        return f"Got it. Coming back to your experience — can you give me a concrete example of a result you achieved?"
    if comp:
        return f"Noted. Let's get back to your {comp.name.replace('_', ' ')} experience — can you walk me through a specific project from your resume?"
    return "Noted. Let's refocus on your professional experience — can you tell me about a technical project from your background?"

FALLBACK_BY_STAGE: Dict[str, List[str]] = {
    "clarification": [
        "What was your specific role — were you building it or supporting others?",
        "Walk me through what you personally worked on in that project.",
        "How big was the team and what part did you own?",
        "What did you deliver from start to finish on your own?",
        "Which tasks were yours versus what the others handled?",
        "What's one thing only you could have done on that project?",
        "How long did it take and what was your daily responsibility?",
        "If I asked your teammate about your contribution, what would they say?",
        "What was the first thing you built when you joined that project?",
        "What would have broken if you hadn't been involved?",
    ],
    "example": [
        "Name one specific project and tell me what happened.",
        "Give me a real situation — goal, what you did, result.",
        "What's the most recent time you dealt with this? Walk me through it.",
        "Pick the example you're most proud of and break it down.",
        "Tell me about a time this went wrong. What did you do?",
        "What's a project where you had to figure something out yourself?",
        "Describe one technical decision you made that had a real impact.",
        "What's the hardest problem you solved in the last year?",
        "Tell me about a deliverable you owned completely.",
        "Give me one example where you had to learn something fast to get it done.",
    ],
    "challenge": [
        "What was the hardest part — what nearly blocked the whole thing?",
        "What constraint made this genuinely difficult?",
        "What would have happened if you hadn't solved that problem?",
        "What was the biggest risk you had to manage?",
        "What part of this did you almost give up on?",
        "What's the thing that kept you up at night on that project?",
        "What broke unexpectedly and how did you recover?",
        "What did you try first that didn't work?",
        "What skill or knowledge were you missing that slowed you down?",
        "What was the decision you were least confident about?",
    ],
    "decision": [
        "What options did you consider and why did you pick that one?",
        "What did you say no to in order to make this happen?",
        "If you had more time, would you have done it differently?",
        "What trade-off did you make that you weren't fully comfortable with?",
        "Who disagreed with your approach and how did you handle that?",
        "What data did you use to make that call?",
        "What would have gone wrong if you'd chosen the other option?",
        "Which decision had the biggest downstream impact?",
        "What's something you'd change about that decision today?",
        "How did you convince the team to go with your approach?",
    ],
    "complete": [
        "What measurable impact did that have — any numbers?",
        "What would you do differently if you had to do it again?",
        "How did this change the way you approach similar problems now?",
        "Did this get used in production? What feedback did you get?",
        "What did you learn from this that you've applied since?",
        "How did this compare to what you expected when you started?",
        "What would the next version of this look like?",
        "Who else benefited from what you built?",
        "What's still broken or incomplete about the solution?",
        "If you were hiring someone to maintain this, what would you tell them?",
    ],
}

class DepthStage(Enum):
    CLARIFICATION = "clarification"
    EXAMPLE       = "example"
    CHALLENGE     = "challenge"
    DECISION      = "decision"
    COMPLETE      = "complete"

class AnswerQuality(Enum):
    SUFFICIENT = "sufficient"
    VAGUE      = "vague"
    EVASIVE    = "evasive"
    INCOMPLETE = "incomplete"

@dataclass
class Evidence:
    project_name            : Optional[str] = None
    specific_action         : Optional[str] = None
    constraint              : Optional[str] = None
    metric                  : Optional[str] = None
    outcome                 : Optional[str] = None
    decision_rationale      : Optional[str] = None
    alternative_considered  : Optional[str] = None
    ownership_level         : Optional[str] = None

@dataclass
class Competency:
    name         : str
    depth_stage  : DepthStage = DepthStage.CLARIFICATION
    turns_spent  : int = 0
    evidence     : Evidence = field(default_factory=Evidence)
    keywords     : List[str] = field(default_factory=list)  # For session_manager compatibility
    
    def should_wrap(self) -> bool:
        return (
            self.depth_stage == DepthStage.COMPLETE or
            self.turns_spent >= TURNS_PER_COMPETENCY
        )

    @property
    def is_complete(self) -> bool:
        """Alias for session_manager compatibility"""
        return self.should_wrap()

@dataclass
class InterviewState:
    resume_text               : str = ""
    jd_text                   : str = ""
    competencies              : List[Competency] = None  # Made optional for backward compatibility
    use_predefined_questions  : bool = False
    predefined_questions      : List[str] = field(default_factory=lambda: PREDEFINED_OPENING_QUESTIONS.copy())
    predefined_question_idx   : int = 0
    current_competency_idx    : int = 0
    conversation_history      : List[Tuple[str, str]] = field(default_factory=list)
    asked_question_semantics  : List[frozenset] = field(default_factory=list)
    total_questions_asked     : int = 0
    max_questions             : int = 20
    closing_triggered         : bool = False
    
    # NEW: Enhanced memory systems
    scratchpad               : Scratchpad = field(default_factory=Scratchpad)
    task_memory              : TaskMemory = field(default_factory=TaskMemory)
    error_recovery           : ErrorRecovery = field(default_factory=ErrorRecovery)
    
    def __post_init__(self):
        """Initialize default competencies if none provided"""
        # If upstream did not provide competencies, enable predefined opener flow.
        if self.competencies is None:
            self.use_predefined_questions = True
            self.competencies = self._extract_competencies_from_jd()
        elif len(self.competencies) == 0:
            self.use_predefined_questions = True
            self.competencies = self._extract_competencies_from_jd()
    
    def _extract_competencies_from_jd(self) -> List[Competency]:
        """Extract competencies from job description or use defaults"""
        default_comps = [
            "technical_skills",
            "problem_solving", 
            "communication",
            "teamwork",
            "project_experience"
        ]
        
        # If JD is available, try to extract relevant competencies
        if self.jd_text:
            jd_lower = self.jd_text.lower()
            comps = []
            
            # Technical skills
            if any(keyword in jd_lower for keyword in ["backend", "api", "server", "python", "java", "node"]):
                comps.append("backend_development")
            if any(keyword in jd_lower for keyword in ["frontend", "react", "vue", "angular", "ui"]):
                comps.append("frontend_development")
            if any(keyword in jd_lower for keyword in ["database", "sql", "postgres", "mongo"]):
                comps.append("database_management")
            if any(keyword in jd_lower for keyword in ["system design", "architecture", "scalability"]):
                comps.append("system_design")
            if any(keyword in jd_lower for keyword in ["devops", "ci/cd", "deployment", "docker"]):
                comps.append("devops")
            
            # Always add problem solving and communication
            if "problem_solving" not in comps:
                comps.append("problem_solving")
            if "communication" not in comps:
                comps.append("communication")
            
            # If we found specific competencies, use them (limit to 5)
            if len(comps) >= 3:
                return [Competency(name=comp) for comp in comps[:5]]
        
        # Fallback to defaults
        return [Competency(name=comp) for comp in default_comps]
    
    def get_current_competency(self) -> Optional[Competency]:
        if 0 <= self.current_competency_idx < len(self.competencies):
            return self.competencies[self.current_competency_idx]
        return None
    
    def advance_competency(self):
        # Clear scratchpad when moving to new competency
        self.scratchpad.clear()
        self.error_recovery = ErrorRecovery()  # Reset error recovery
        self.current_competency_idx += 1
    
    def add_turn(self, speaker: str, text: str):
        self.conversation_history.append((speaker, text))
        if speaker == "interviewer":
            self.total_questions_asked += 1
    
    def should_close(self) -> bool:
        return self.total_questions_asked >= self.max_questions
    
    def get_recent_candidate_context(self, n: int = 3) -> str:
        candidate_turns = [text for speaker, text in self.conversation_history if speaker == "candidate"]
        return " ".join(candidate_turns[-n:])

def _is_meta_commentary(text: str) -> bool:
    lower = text.lower().strip()
    if len(lower) < 3:
        return False
    for pattern in META_COMMENTARY_PATTERNS:
        if re.search(pattern, lower):
            return True
    return False

def extract_evidence(text: str, existing: Evidence) -> Evidence:
    """Extract concrete evidence from candidate response"""
    new_ev = Evidence(
        project_name=existing.project_name,
        specific_action=existing.specific_action,
        constraint=existing.constraint,
        metric=existing.metric
    )
    
    # Project names (capitalized words, acronyms, or quoted strings)
    if not new_ev.project_name:
        project_matches = re.findall(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*|[A-Z]{2,})\b', text)
        if project_matches:
            new_ev.project_name = project_matches[0]
    
    # Specific actions (verb phrases)
    action_verbs = ['built', 'designed', 'implemented', 'created', 'developed', 'optimized', 'reduced']
    for verb in action_verbs:
        if verb in text.lower() and not new_ev.specific_action:
            new_ev.specific_action = verb
            break
    
    # Constraints (time, resource, scale mentions)
    constraint_indicators = ['tight deadline', 'limited', 'without', 'only had', 'constraint']
    for indicator in constraint_indicators:
        if indicator in text.lower() and not new_ev.constraint:
            new_ev.constraint = indicator
            break
    
    # Metrics (numbers with units or percentages)
    if not new_ev.metric:
        metric_match = re.search(r'(\d+\.?\d*\s*(?:%|percent|ms|seconds|users|requests|MB|GB))', text)
        if metric_match:
            new_ev.metric = metric_match.group(1)
    
    return new_ev

def assess_answer_quality(text: str, stage: DepthStage) -> AnswerQuality:
    """Assess the quality of candidate's answer"""
    words = text.split()
    word_count = len(words)
    
    # Evasive signals
    evasive_phrases = ["i don't know", "not sure", "can't remember", "don't recall"]
    if any(phrase in text.lower() for phrase in evasive_phrases):
        return AnswerQuality.EVASIVE
    
    # Vague signals
    vague_words = ["maybe", "kind of", "sort of", "probably", "i think"]
    vague_count = sum(1 for word in vague_words if word in text.lower())
    if vague_count >= 2 and word_count < 20:
        return AnswerQuality.VAGUE
    
    # Stage-specific sufficiency checks
    if stage == DepthStage.CLARIFICATION:
        return AnswerQuality.SUFFICIENT if word_count >= 10 else AnswerQuality.INCOMPLETE
    elif stage == DepthStage.EXAMPLE:
        has_specifics = bool(re.search(r'\b[A-Z][a-z]+|we\s+(built|created|implemented)', text))
        return AnswerQuality.SUFFICIENT if has_specifics and word_count >= 15 else AnswerQuality.INCOMPLETE
    elif stage in (DepthStage.CHALLENGE, DepthStage.DECISION):
        return AnswerQuality.SUFFICIENT if word_count >= 20 else AnswerQuality.INCOMPLETE
    else:
        return AnswerQuality.SUFFICIENT

def should_advance_stage(current_stage: DepthStage, quality: AnswerQuality, evidence: Evidence) -> bool:
    """Decide if we should advance to next depth stage"""
    if quality != AnswerQuality.SUFFICIENT:
        return False
    
    if current_stage == DepthStage.CLARIFICATION:
        return evidence.project_name is not None or evidence.specific_action is not None
    elif current_stage == DepthStage.EXAMPLE:
        return evidence.specific_action is not None
    elif current_stage == DepthStage.CHALLENGE:
        return evidence.constraint is not None
    elif current_stage == DepthStage.DECISION:
        return True
    else:
        return False

def next_stage(current: DepthStage) -> DepthStage:
    """Move to next depth stage"""
    stages = [DepthStage.CLARIFICATION, DepthStage.EXAMPLE, DepthStage.CHALLENGE, 
              DepthStage.DECISION, DepthStage.COMPLETE]
    idx = stages.index(current)
    return stages[min(idx + 1, len(stages) - 1)]

def repair_question(quality: AnswerQuality, stage: DepthStage, evidence: Evidence) -> str:
    """Generate a repair question based on quality issue"""
    if quality == AnswerQuality.EVASIVE:
        if evidence.project_name:
            return f"No problem. Let's focus on {evidence.project_name} — what was your day-to-day work there?"
        return "That's okay. Pick any project from your resume — what was your main responsibility?"
    
    if quality == AnswerQuality.VAGUE:
        return "Got it. Can you be more specific — give me one concrete example with details?"
    
    # Incomplete
    return "I see. Walk me through that step by step — what exactly did you do?"

def generate_recap(comp: Competency) -> str:
    """Generate a brief recap of the competency discussion"""
    cue = random.choice(LISTENING_CUES)
    return f"{cue}"

def generate_greeting(state: InterviewState) -> str:
    """Generate interview opening greeting"""
    if state.use_predefined_questions and state.predefined_question_idx < len(state.predefined_questions):
        opening = state.predefined_questions[state.predefined_question_idx]
        state.predefined_question_idx += 1
        return opening

    greetings = [
        "Hi! Thanks for joining. Let's dive right in — tell me about a recent project from your experience.",
        "Hello! Great to meet you. Let's start with your background — walk me through a key project you've worked on.",
        "Hi there! Let's get started. Can you share a specific technical project you're proud of?"
    ]
    return random.choice(greetings)

def generate_closing() -> str:
    """Generate interview closing statement"""
    closings = [
        "Thanks for sharing all that detail. That's all I have for you today — do you have any questions for me?",
        "Great, I think that covers what I needed to know. Any questions you'd like to ask about the role or team?",
        "Perfect. That gives me a clear picture. What questions do you have for us?"
    ]
    return random.choice(closings)

def detect_candidate_intent(text: str) -> str:
    """Simple intent detection (kept for backward compatibility)"""
    sentiment = detect_sentiment(text)
    intent = classify_intent(text, sentiment)
    
    if intent == UserIntent.REDIRECT:
        return "redirect"
    elif intent == UserIntent.COMPLAINT:
        return "complaint"
    return "answer"

def extract_question_semantics(question: str) -> frozenset:
    """
    Extract meaningful semantic tokens from a question for deduplication.
    Returns a frozenset of stemmed content words (length > 3, not stopwords).
    """
    STOPWORDS = {
        'what', 'how', 'when', 'where', 'why', 'can', 'could', 'would', 'will',
        'tell', 'about', 'your', 'you', 'did', 'does', 'have', 'had', 'were',
        'was', 'are', 'the', 'that', 'this', 'with', 'from', 'into', 'through',
        'give', 'walk', 'talk', 'share', 'describe', 'explain', 'just', 'also',
        'more', 'some', 'most', 'much', 'very', 'then', 'than', 'them', 'they',
        'there', 'their', 'been', 'being', 'make', 'made', 'take', 'took',
        'like', 'well', 'even', 'back', 'each', 'such', 'come', 'here', 'said',
    }
    words = re.findall(r"[a-z]+", question.lower())
    tokens = frozenset(
        w for w in words
        if len(w) > 3 and w not in STOPWORDS
    )
    return tokens

def check_semantic_repeat(new_tokens: frozenset, history: List[frozenset]) -> bool:
    """
    True if the new question is too similar to any of the last 8 asked.
    Uses Jaccard similarity: overlap / union.
    Threshold 0.45 — questions sharing 45%+ of content words are considered repeats.
    """
    if not new_tokens:
        return False
    for old_tokens in history[-8:]:
        if not old_tokens:
            continue
        intersection = len(new_tokens & old_tokens)
        union = len(new_tokens | old_tokens)
        if union == 0:
            continue
        similarity = intersection / union
        if similarity >= 0.45:
            return True
    return False

def _pick_non_repeat(candidates: List[str], history: List[frozenset]) -> Optional[str]:
    """
    Pick the first candidate whose semantics don't repeat history.
    Returns None if all are repeats.
    """
    for c in candidates:
        tokens = extract_question_semantics(c)
        if not check_semantic_repeat(tokens, history):
            return c
    return None

def clean_reply(text: str) -> str:
    """
    Clean LLM reply — strip ALL label/header prefixes that small models tend to output.
    Ollama qwen2.5 often outputs structured text like:
      ACKNOWLEDGEMENT: ...\nFOLLOW-UP QUESTION: ...
    We want ONLY the final question, no labels, no acks.
    """
    # Remove markdown bold/italic
    text = re.sub(r'\*\*|\*|_', '', text)

    # Strip leading role labels (Interviewer:, AI:, etc.)
    text = re.sub(r'^(interviewer|assistant|ai|bot)\s*:\s*', '', text, flags=re.IGNORECASE)

    # Remove ALL structured label lines  anything ending in a colon on its own line
    # e.g. "ACKNOWLEDGEMENT:", "FOLLOW-UP QUESTION:", "FOURTH QUESTION (...):", etc.
    text = re.sub(
        r'^[A-Z][A-Z0-9 _\-\(\)]+:\s*',  # label at start of string
        '', text, flags=re.IGNORECASE
    )

    # Split on double-newline or labelled sections and grab the LAST non-empty segment
    # that contains a question mark (the actual follow-up question)
    segments = re.split(r'\n{2,}', text.strip())
    question_segments = [s.strip() for s in segments if '?' in s]
    if question_segments:
        text = question_segments[-1]  # take the last question segment
    elif segments:
        text = segments[-1].strip()

    # Strip any remaining inline label prefix on the chosen segment
    text = re.sub(
        r'^[A-Z][A-Z0-9 _\-\(\)]+:\s*',
        '', text, flags=re.IGNORECASE
    )

    # Remove "Candidate just said: ..." contamination
    text = re.sub(r"Candidate just said:.*$", '', text, flags=re.IGNORECASE | re.DOTALL)

    # Remove any trailing/leading speaker labels
    text = re.sub(r'(Candidate|Interviewer)\s*:.*$', '', text, flags=re.IGNORECASE | re.DOTALL)

    return text.strip()

def enforce_single_question(text: str) -> str:
    """Ensure response contains only one question"""
    sentences = re.split(r'[.!?]\s+', text)
    questions = [s for s in sentences if '?' in s]
    
    if len(questions) > 1:
        # Keep first question + context
        non_questions = [s for s in sentences if '?' not in s]
        if non_questions:
            return f"{non_questions[0]}. {questions[0]}?"
        return questions[0] + ("?" if not questions[0].endswith("?") else "")
    
    return text

def _strip_incomplete_sentence(text: str) -> str:
    """Remove incomplete trailing sentence"""
    sentences = text.split('.')
    if len(sentences) > 1 and len(sentences[-1].strip().split()) < 4:
        return '.'.join(sentences[:-1]) + '.'
    return text

def has_detail_mirroring(reply: str, user_text: str, evidence: Evidence) -> bool:
    """
    Returns True if the reply is a legitimate interview question — i.e. it is NOT
    a hallucination or completely off-topic response.

    The purpose of this check is ONLY to catch replies like:
      - Talking about themselves ("I think you should...")
      - Bringing up completely unrelated topics (weather, politics, etc.)
      - Reproducing the candidate's words back verbatim with no question

    It should NOT reject a good follow-up question just because it doesn't
    repeat the candidate's exact words. Ollama frequently asks valid probing
    questions using different vocabulary than the candidate used.
    """
    reply_lower = reply.lower()

    #  HARD REJECT: reply is not a question at all 
    # If it has no question mark AND is long, it's probably not a valid response
    if '?' not in reply and len(reply.split()) > 20:
        return False

    #  HARD REJECT: self-referential / meta replies 
    BAD_PATTERNS = [
        r"\bi('m| am) not sure\b",
        r"\bi don't (know|understand|have)\b",
        r"\bplease (provide|give me|tell me)\b",
        r"\bthank you for (your|the)\b",
        r"\blet me know if\b",
        r"\bfeel free to\b",
        r"\bas an (ai|interviewer|assistant)\b",
        r"^candidate[,\s]",          # starts with "Candidate,"
        r"^interviewee[,\s]",        # starts with "Interviewee,"
    ]
    for pat in BAD_PATTERNS:
        if re.search(pat, reply_lower):
            return False

    #  HARD REJECT: completely off-topic (personal life, weather, etc.) 
    OFF_TOPIC_HARD = [
        r"\b(weather|sports|politics|religion|family|hobby|hobbies)\b",
        r"\bwhat (do you|did you) (eat|watch|like to do)\b",
    ]
    for pat in OFF_TOPIC_HARD:
        if re.search(pat, reply_lower):
            return False

    #  ACCEPT: anything else is considered a valid probing question 
    # Ollama's questions about tools, processes, decisions, outcomes, challenges
    # are all valid even if they use different words than the candidate.
    return True

def build_anchored_followup(state: InterviewState, user_text: str, comp: Competency) -> str:
    """Build followup anchored to candidate's actual words — never use filler words."""
    FILLER_WORDS = {
        'uh', 'um', 'yeah', 'yes', 'no', 'oh', 'ah', 'got', 'but', 'and', 'so',
        'the', 'let', 'for', 'well', 'now', 'okay', 'ok', 'sure', 'right', 'just',
        'also', 'then', 'like', 'have', 'had', 'was', 'are', 'can', 'did', 'does',
        'with', 'this', 'that', 'from', 'into', 'they', 'their', 'there', 'it',
        'its', 'will', 'would', 'could', 'should', 'been', 'were', 'said',
        # Common sentence starters that are NOT project/tech names
        'first', 'then', 'when', 'while', 'after', 'before', 'since', 'about',
    }

    # Only extract capitalized proper nouns that are real tech terms or project names
    words = user_text.split()
    entity_candidates = []
    for w in words:
        clean = w.strip('.,!?"\')').lower()
        if (
            w and w[0].isupper()
            and len(clean) > 3
            and clean not in FILLER_WORDS
            and not clean.isdigit()
        ):
            entity_candidates.append(w.strip('.,!?"\''))

    # Use the first valid entity found
    if entity_candidates:
        entity = entity_candidates[0]
        state.scratchpad.add_entity(entity, 'project', user_text[:50])

    # Prefer evidence we've already collected
    if comp.evidence.project_name and comp.evidence.project_name.lower() not in FILLER_WORDS:
        pn = comp.evidence.project_name
        return f"On the {pn} project — what was the hardest technical problem you faced?"

    if comp.evidence.specific_action:
        return f"When you {comp.evidence.specific_action} — what was the outcome?"

    if entity_candidates:
        entity = entity_candidates[0]
        return f"Tell me more about {entity} — what specific problem were you trying to solve?"

    # No good entity  use stage-appropriate fallback from the pool
    stage_key = comp.depth_stage.value
    fallbacks = FALLBACK_BY_STAGE.get(stage_key, FALLBACK_BY_STAGE["example"])
    chosen = _pick_non_repeat(fallbacks, state.asked_question_semantics)
    return chosen if chosen else fallbacks[0]

def build_prompt(user_text: str, state: InterviewState, comp: Competency) -> str:
    """Build prompt for LLM with full context"""
    recent_history = state.conversation_history[-6:]
    history_str = "\n".join([f"{speaker}: {text}" for speaker, text in recent_history])
    
    return f"""{SYSTEM_PROMPT}

Resume Context:
{state.resume_text[:500]}

Job Description Context:
{state.jd_text[:500]}

Current Competency Being Evaluated: {comp.name.replace('_', ' ')}
Current Depth Stage: {comp.depth_stage.value}

Evidence Collected So Far:
- Project: {comp.evidence.project_name or 'None'}
- Action: {comp.evidence.specific_action or 'None'}
- Constraint: {comp.evidence.constraint or 'None'}
- Metric: {comp.evidence.metric or 'None'}

Recent Conversation:
{history_str}

Candidate just said: "{user_text}"

Generate ONE short acknowledgment + ONE specific follow-up question that probes for the missing evidence element. Keep under 35 words total. Reference specific details from their answer."""

def _reply_and_track(state: InterviewState, reply: str) -> str:
    """Add reply to history and return it"""
    state.add_turn("interviewer", reply)
    return reply

#
# LLM BACKEND CALLS (unchanged from original)
#

async def _run_groq(prompt: str) -> str:
    """Call Groq API"""
    try:
        from groq import AsyncGroq
        client = AsyncGroq(api_key=GROQ_API_KEY)
        
        response = await asyncio.wait_for(
            client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=100,
            ),
            timeout=LLM_TIMEOUT_SECONDS
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        raise

async def _run_ollama(prompt: str, model: str) -> str:
    """Call Ollama via HTTP REST API (more reliable than Python client)"""
    import urllib.request
    import json as _json

    payload = _json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": prompt}
        ],
        "stream": False,
        "options": {"temperature": 0.7, "num_predict": 80}
    }).encode("utf-8")

    def _http_call():
        req = urllib.request.Request(
            f"{OLLAMA_HOST}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8")
            data = _json.loads(body)
            # Ollama response: {"message": {"role": "assistant", "content": "..."}}
            content = data.get("message", {}).get("content", "").strip()
            if not content:
                raise ValueError(f"Empty content in Ollama response: {list(data.keys())}")
            return content

    return await asyncio.wait_for(
        asyncio.to_thread(_http_call),
        timeout=LLM_TIMEOUT_SECONDS + 2,
    )

async def _call_llm_with_fallback(
    prompt: str,
    comp: Competency,
    state: InterviewState,
    user_text: str,
) -> str:
    """
    ✅ Self-Hosted LLM call order (100% local-first):
    1. Ollama qwen2.5:0.5b (Primary - Fastest, local)
    2. Ollama qwen2.5:1.5b (Fallback 1 - Better quality, local)
    3. Ollama tinyllama (Fallback 2 - Alternative, local)
    4. Groq (Final fallback - Cloud backup)
    5. Curated fallback (Always works)
    
    ✅ ALL 5 ENHANCEMENT LAYERS ARE INTACT - Nothing touched!
    """

    #  Quick Ollama connectivity check 
    # Avoids trying all 3 models when Ollama server is simply down
    _ollama_alive = False
    try:
        import urllib.request as _ur
        _ur.urlopen(f"{OLLAMA_HOST}/api/tags", timeout=2).read()
        _ollama_alive = True
    except Exception as _e:
        print(f"WARNING: Ollama server unreachable ({_e}) — skipping to Groq")

    if _ollama_alive:
        #  Attempt 1: Ollama Primary (qwen2.5:0.5b) 
        try:
            print(f"DEBUG: Using Ollama {OLLAMA_MODEL_1}")
            raw = await _run_ollama(prompt, OLLAMA_MODEL_1)
            if raw and len(raw.split()) >= 4:
                reply = enforce_single_question(clean_reply(raw))
                reply = _strip_incomplete_sentence(reply)
                if len(reply.split()) >= 5:
                    print(f"DEBUG: Ollama {OLLAMA_MODEL_1} reply: '{reply}'")
                    return OutputValidator.sanitize(reply, comp, state)
        except Exception as e:
            print(f"ERROR: Ollama {OLLAMA_MODEL_1} failed: {type(e).__name__}: {e}")

        #  Attempt 2: Ollama Fallback 1 (qwen2.5:1.5b) 
        try:
            print(f"DEBUG: Trying Ollama {OLLAMA_MODEL_2}")
            raw = await _run_ollama(prompt, OLLAMA_MODEL_2)
            if raw and len(raw.split()) >= 4:
                reply = enforce_single_question(clean_reply(raw))
                reply = _strip_incomplete_sentence(reply)
                if len(reply.split()) >= 5:
                    print(f"DEBUG: Ollama {OLLAMA_MODEL_2} reply: '{reply}'")
                    return OutputValidator.sanitize(reply, comp, state)
        except Exception as e:
            print(f"ERROR: Ollama {OLLAMA_MODEL_2} failed: {type(e).__name__}: {e}")

        #  Attempt 3: Ollama Fallback 2 (tinyllama) 
        try:
            print(f"DEBUG: Trying Ollama {OLLAMA_MODEL_3}")
            raw = await _run_ollama(prompt, OLLAMA_MODEL_3)
            if raw and len(raw.split()) >= 4:
                reply = enforce_single_question(clean_reply(raw))
                reply = _strip_incomplete_sentence(reply)
                if len(reply.split()) >= 5:
                    print(f"DEBUG: Ollama {OLLAMA_MODEL_3} reply: '{reply}'")
                    return OutputValidator.sanitize(reply, comp, state)
        except Exception as e:
            print(f"ERROR: Ollama {OLLAMA_MODEL_3} failed: {type(e).__name__}: {e}")
            print("INFO: All Ollama models failed — falling back to cloud (Groq)")

    #  Attempt 4: Groq (Cloud Fallback) 
    if GROQ_API_KEY:
        try:
            print("DEBUG: Ollama unavailable — trying Groq backup")
            raw = await _run_groq(prompt)
            if raw and len(raw.split()) >= 4:
                reply = enforce_single_question(clean_reply(raw))
                reply = _strip_incomplete_sentence(reply)
                if len(reply.split()) >= 5:
                    print(f"DEBUG: Groq reply: '{reply}'")
                    return OutputValidator.sanitize(reply, comp, state)
        except asyncio.TimeoutError:
            print("WARNING: Groq timed out")
        except Exception as e:
            print(f"ERROR: Groq backup failed: {e}")

    #  Attempt 5: Curated fallback 
    print("DEBUG: All LLM backends failed — using curated fallback")
    fallback = build_anchored_followup(state, user_text, comp)
    return OutputValidator.sanitize(fallback, comp, state)

#
# MAIN ENTRY POINT (ENHANCED WITH ALL 5 LAYERS)
#

async def ask_llm(user_text: str, state: InterviewState) -> str:
    """
    🚀 ENHANCED Main LLM entry point with all 5 layers integrated
    
    Layer 1: Intent Classification & Sentiment Detection
    Layer 2: Chain-of-Thought Reasoning
    Layer 3: Dynamic Memory & Context Management
    Layer 4: Multi-Tier Error Recovery
    Layer 5: Output Guardrails & Sanitization
    """
    
    #
    # LAYER 1: INTENT CLASSIFICATION & SENTIMENT DETECTION
    #
    sentiment = detect_sentiment(user_text)
    intent = classify_intent(user_text, sentiment)
    
    print(f"DEBUG: Intent={intent.value}, Sentiment={sentiment.value}")
    
    # Handle meta-commentary
    if _is_meta_commentary(user_text):
        print(f"DEBUG: Meta-commentary ignored: '{user_text}'")
        comp = state.get_current_competency()
        if comp and comp.evidence.specific_action:
            return f"Got it. Coming back to when you {comp.evidence.specific_action} — what was the trickiest part?"
        if comp and comp.evidence.project_name:
            return f"Sure. About {comp.evidence.project_name} — what was your specific role there?"
        if comp:
            return build_anchored_followup(state, user_text, comp)
        return "Got it. Which specific backend project from your resume should we discuss?"
    
    # Handle off-topic
    if _is_off_topic(user_text):
        print(f"DEBUG: Off-topic detected — redirecting: '{user_text[:60]}'")
        state.add_turn("candidate", user_text)
        state.task_memory.add_interruption("off_topic")
        redirect = _get_redirect(state)
        return _reply_and_track(state, redirect)
    
    # Add to history
    state.add_turn("candidate", user_text)
    
    # Handle complaints with empathy
    if intent == UserIntent.COMPLAINT:
        state.error_recovery.clarification_attempts += 1
        if state.error_recovery.should_escalate():
            return _reply_and_track(state, get_escalation_message())
        return _reply_and_track(
            state,
            "I understand this is challenging. Let me try asking differently — what's one technical project you're most proud of?"
        )
    
    # Handle redirect requests
    if intent == UserIntent.REDIRECT:
        state.advance_competency()
        nxt = state.get_current_competency()
        if nxt:
            state.task_memory.add_topic(nxt.name)
            reply = f"Sure. Let's talk about {nxt.name.replace('_', ' ')}. Can you share a specific example from your experience?"
        else:
            reply = generate_closing()
        return _reply_and_track(state, reply)

    # If competencies were not provided, ask predefined interview questions first.
    if state.use_predefined_questions and state.predefined_question_idx < len(state.predefined_questions):
        next_question = state.predefined_questions[state.predefined_question_idx]
        state.predefined_question_idx += 1
        return _reply_and_track(state, next_question)
    
    # Check question limit
    if state.should_close():
        state.closing_triggered = True
        closing = generate_closing()
        print(f"DEBUG: Question limit reached ({state.total_questions_asked}/{state.max_questions})")
        return _reply_and_track(state, "__CLOSING__:" + closing)
    
    # Get current competency
    comp = state.get_current_competency()
    if not comp:
        state.closing_triggered = True
        closing = generate_closing()
        return _reply_and_track(state, "__CLOSING__:" + closing)
    
    #
    # LAYER 2: CHAIN-OF-THOUGHT REASONING
    #
    cot = reason_about_response(user_text, comp, state)
    print(f"DEBUG: CoT Decision={cot.final_decision}, Confidence={cot.overall_confidence:.2f}")
    
    for i, step in enumerate(cot.steps):
        print(f"  Step {i+1}: {step.observation} → {step.conclusion} (conf={step.confidence:.2f})")
    
    #
    # LAYER 3: DYNAMIC MEMORY & CONTEXT MANAGEMENT
    #
    # Extract and store entities in scratchpad
    accumulated_text = state.get_recent_candidate_context(n=4)
    comp.evidence = extract_evidence(accumulated_text, comp.evidence)
    
    # Update scratchpad with new entities
    if comp.evidence.project_name:
        state.scratchpad.add_entity(comp.evidence.project_name, 'project', user_text[:50])
    if comp.evidence.specific_action:
        state.scratchpad.add_entity(comp.evidence.specific_action, 'action', user_text[:50])
    
    # Track conversation trajectory
    state.task_memory.add_topic(f"{comp.name} - {comp.depth_stage.value}")
    
    #
    # LAYER 4: MULTI-TIER ERROR RECOVERY
    #
    quality = assess_answer_quality(accumulated_text, comp.depth_stage)
    print(f"DEBUG: Quality={quality.value} stage={comp.depth_stage.value}")
    
    # Check if we need clarification
    if intent == UserIntent.CLARIFICATION_NEEDED or quality in [AnswerQuality.VAGUE, AnswerQuality.EVASIVE]:

        # Tier 1: Clarification Prompts
        if state.error_recovery.should_clarify():
            state.error_recovery.clarification_attempts += 1
            clarification = get_clarification_prompt(comp, state.error_recovery.clarification_attempts)
            sem = extract_question_semantics(clarification)
            if check_semantic_repeat(sem, state.asked_question_semantics):
                # Pick a non-repeat fallback instead
                stage_key = comp.depth_stage.value
                fallbacks = FALLBACK_BY_STAGE.get(stage_key, FALLBACK_BY_STAGE["example"])
                chosen = _pick_non_repeat(fallbacks, state.asked_question_semantics)
                if chosen:
                    clarification = chosen
                    sem = extract_question_semantics(clarification)
            print(f"DEBUG: Clarification tier 1 (attempt {state.error_recovery.clarification_attempts})")
            state.asked_question_semantics.append(sem)
            return _reply_and_track(state, clarification)

        # Tier 2: Educational Responses
        elif state.error_recovery.should_educate():
            state.error_recovery.educational_attempts += 1
            education = get_educational_response(comp)
            sem = extract_question_semantics(education)
            if not check_semantic_repeat(sem, state.asked_question_semantics):
                state.asked_question_semantics.append(sem)
            print(f"DEBUG: Educational tier 2 (attempt {state.error_recovery.educational_attempts})")
            return _reply_and_track(state, education)

        # Tier 3: Human Escalation
        elif state.error_recovery.should_escalate():
            state.error_recovery.escalation_triggered = True
            escalation = get_escalation_message()
            print("DEBUG: Escalating to human agent (tier 3)")
            return _reply_and_track(state, escalation)
    
    # Reset error recovery on good answer
    if quality == AnswerQuality.SUFFICIENT:
        state.error_recovery = ErrorRecovery()
    
    # Repair ladder for early turns
    if quality != AnswerQuality.SUFFICIENT and comp.turns_spent <= 2:
        rq = repair_question(quality, comp.depth_stage, comp.evidence)
        rq = enforce_single_question(clean_reply(rq))
        sem = extract_question_semantics(rq)
        if not check_semantic_repeat(sem, state.asked_question_semantics):
            state.asked_question_semantics.append(sem)
            return _reply_and_track(state, rq)
    
    # Advance stage based on CoT decision
    if cot.final_decision == "advance_stage" and should_advance_stage(comp.depth_stage, quality, comp.evidence):
        comp.depth_stage = next_stage(comp.depth_stage)
        print(f"DEBUG: Advanced to stage={comp.depth_stage.value}")
    
    # Wrap competency if exhausted
    if comp.should_wrap():
        recap = generate_recap(comp)
        state.advance_competency()
        nxt = state.get_current_competency()
        if nxt and not state.should_close():
            state.task_memory.add_topic(nxt.name)
            msg = f"{recap} Let's move on. Tell me about a time you dealt with {nxt.name.replace('_', ' ')} — give me a specific example."
            msg = enforce_single_question(clean_reply(msg))
        else:
            state.closing_triggered = True
            msg = "__CLOSING__:" + generate_closing()
        sem = extract_question_semantics(msg)
        state.asked_question_semantics.append(sem)
        return _reply_and_track(state, msg)
    
    #
    # LAYER 5: OUTPUT GUARDRAILS & SANITIZATION (in _call_llm_with_fallback)
    #
    # Call LLM with fallback chain (sanitization happens inside)
    prompt = build_prompt(user_text, state, comp)
    reply = await _call_llm_with_fallback(prompt, comp, state, user_text)
    
    #  Ensure reply is anchored to candidate's actual words 
    if not has_detail_mirroring(reply, user_text, comp.evidence):
        print("DEBUG: Non-anchored LLM reply — building anchored followup")
        reply = build_anchored_followup(state, user_text, comp)
        reply = OutputValidator.sanitize(reply, comp, state)

    #  Semantic dedup  pick a non-repeat reply 
    sem = extract_question_semantics(reply)

    if check_semantic_repeat(sem, state.asked_question_semantics):
        print("DEBUG: Semantic repeat detected — searching fallback pool")
        stage_key = comp.depth_stage.value
        fallbacks = FALLBACK_BY_STAGE.get(stage_key, FALLBACK_BY_STAGE["example"])

        chosen = _pick_non_repeat(fallbacks, state.asked_question_semantics)
        if chosen is None:
            # All stage fallbacks exhausted  try OTHER stages
            for other_stage in ["example", "challenge", "decision", "clarification", "complete"]:
                if other_stage == stage_key:
                    continue
                chosen = _pick_non_repeat(
                    FALLBACK_BY_STAGE.get(other_stage, []),
                    state.asked_question_semantics
                )
                if chosen:
                    print(f"DEBUG: Used cross-stage fallback from '{other_stage}'")
                    break

        if chosen is None:
            # Absolute last resort  advance competency and ask fresh opener
            print("DEBUG: All fallbacks exhausted — advancing competency")
            state.advance_competency()
            nxt = state.get_current_competency()
            if nxt and not state.should_close():
                chosen = f"Let's move on. Tell me about your experience with {nxt.name.replace('_', ' ')}."
            else:
                state.closing_triggered = True
                return _reply_and_track(state, "__CLOSING__:" + generate_closing())

        reply = chosen
        reply = OutputValidator.sanitize(reply, comp, state)
        sem = extract_question_semantics(reply)

    state.asked_question_semantics.append(sem)
    return _reply_and_track(state, reply)


#
# EXAMPLE USAGE / TESTING
#

async def test_enhanced_system():
    """Test the enhanced 5-layer system"""
    
    # Create sample state
    competencies = [
        Competency(name="backend_development"),
        Competency(name="problem_solving"),
        Competency(name="teamwork")
    ]
    
    state = InterviewState(
        competencies=competencies,
        resume_text="Senior Backend Engineer with 5 years experience in Python, Django, PostgreSQL...",
        jd_text="We're looking for a backend engineer with strong Python skills..."
    )
    
    # Test various scenarios
    test_cases = [
        "I worked on a project called DataPipeline where I optimized queries",
        "um, I think maybe I did something like that",  # Vague
        "I don't really know what you mean",  # Confused
        "I already told you about this!",  # Frustrated
        "What about the other requirements?",  # Question
    ]
    
    print("=" * 80)
    print("TESTING ENHANCED 5-LAYER SYSTEM")
    print("=" * 80)
    
    for i, user_input in enumerate(test_cases, 1):
        print(f"\n--- Test Case {i} ---")
        print(f"User: {user_input}")
        response = await ask_llm(user_input, state)
        print(f"Bot: {response}")
        print(f"Error Recovery: clarifications={state.error_recovery.clarification_attempts}, "
              f"education={state.error_recovery.educational_attempts}, "
              f"escalated={state.error_recovery.escalation_triggered}")
        print(f"Scratchpad entities: {len(state.scratchpad.current_entities)}")
        print()

if __name__ == "__main__":
    # Run test
    asyncio.run(test_enhanced_system())
