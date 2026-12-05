from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
import secrets
from threading import Lock
from time import monotonic


@dataclass
class Chat:
    stage: str = "choose"
    messages: deque = field(default_factory=lambda: deque(maxlen=40))
    section: str = "lead"
    session_history: deque | None = None
    service_index: int | None = None
    corporate: bool = False
    values: dict = field(default_factory=dict)
    step: int = 0
    editing: str | None = None
    draft_id: str | None = None

    def say(self, text: str, *, role: str = "bot", **details):
        message = {"role": role, "text": text, **details}
        self.messages.append(message)
        if self.session_history is not None:
            self.session_history.append({"section": self.section, **message})


@dataclass
class LeadDraft:
    service: str
    values: dict
    problem_text: str
    summary: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))


@dataclass
class AssistantChat(Chat):
    pending: bool = False
    failed: bool = False
    draft: LeadDraft | None = None
    confirmed_id: str | None = None


@dataclass
class Session:
    id: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    section: str = "home"
    revision: int = 0
    faq_index: int | None = None
    pending_entry: str | None = None
    lead_picker: bool = False
    assistant_welcome: bool = True
    history: deque = field(default_factory=lambda: deque(maxlen=40))
    chat: Chat = field(init=False)
    feedback: Chat = field(init=False)
    assistant: AssistantChat = field(init=False)
    lock: Lock = field(default_factory=Lock)
    last_seen: float = field(default_factory=monotonic)
    active: int = 0

    def __post_init__(self):
        self.chat = Chat(session_history=self.history)
        self.feedback = Chat(stage="feedback", section="feedback", session_history=self.history)
        self.assistant = AssistantChat(stage="ai", section="ai", session_history=self.history)


class SessionCapacityError(Exception):
    pass


class Sessions:
    def __init__(self, *, capacity: int = 500, idle_seconds: int = 1800):
        self.capacity = capacity
        self.idle_seconds = idle_seconds
        self._sessions: dict[str, Session] = {}
        self._lock = Lock()

    @contextmanager
    def borrow(self, session_id: str | None, *, create: bool = False):
        with self._lock:
            now = monotonic()
            for key, entry in tuple(self._sessions.items()):
                if not entry.active and not entry.assistant.pending and now - entry.last_seen >= self.idle_seconds:
                    del self._sessions[key]

            session = self._sessions.get(session_id)
            if session is None and create:
                if len(self._sessions) >= self.capacity:
                    idle = min(
                        (entry for entry in self._sessions.values() if not entry.active and not entry.assistant.pending),
                        key=lambda entry: entry.last_seen,
                        default=None,
                    )
                    if idle is None:
                        raise SessionCapacityError
                    del self._sessions[idle.id]
                session = Session()
                self._sessions[session.id] = session
            if session:
                session.active += 1

        if session is None:
            yield None
            return

        try:
            with session.lock:
                yield session
        finally:
            with self._lock:
                session.active -= 1
                session.last_seen = monotonic()
