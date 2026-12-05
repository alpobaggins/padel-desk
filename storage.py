from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('bot_flow', 'ai_consultant')),
    service TEXT NOT NULL,
    name TEXT NOT NULL,
    contact TEXT NOT NULL,
    problem_text TEXT NOT NULL,
    agent_summary TEXT,
    missing_info TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    draft_id TEXT NOT NULL UNIQUE,
    desired_datetime TEXT,
    coach TEXT,
    level TEXT,
    comment TEXT,
    event_date TEXT,
    event_duration TEXT,
    event_format TEXT,
    guest_count INTEGER,
    lunda_rating TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    message_text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

DETAIL_FIELDS = (
    "desired_datetime", "coach", "level", "comment",
    "event_date", "event_duration", "event_format", "guest_count", "lunda_rating",
)
# A blank lunda_rating records an explicit choice of no rating. NULL means it was not collected.


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Storage:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.path, timeout=2)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(leads)")}
            if "lunda_rating" not in columns:
                connection.execute("ALTER TABLE leads ADD COLUMN lunda_rating TEXT")

    def save_lead(
        self, *, session_id: str, draft_id: str, source: str, service: str,
        values: dict, problem_text: str, missing_info: list[str], agent_summary: str | None = None,
    ) -> int:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO leads (
                    session_id, draft_id, source, service, name, contact, problem_text,
                    missing_info, agent_summary, status, created_at,
                    desired_datetime, coach, level, comment,
                    event_date, event_duration, event_format, guest_count, lunda_rating
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(draft_id) DO NOTHING
                """,
                (
                    session_id, draft_id, source, service, values["name"], values["contact"],
                    problem_text, json.dumps(missing_info, ensure_ascii=False), agent_summary,
                    "new", _now(), *(values.get(key) for key in DETAIL_FIELDS),
                ),
            )
            receipt = self._receipt(connection, session_id, draft_id)
            if receipt is None:
                raise sqlite3.IntegrityError("Draft is not owned by this session")
        return receipt

    @staticmethod
    def _receipt(connection, session_id: str, draft_id: str) -> int | None:
        row = connection.execute(
            "SELECT id FROM leads WHERE session_id = ? AND draft_id = ?",
            (session_id, draft_id),
        ).fetchone()
        return row[0] if row else None

    def receipt(self, session_id: str, draft_id: str) -> int | None:
        with self._connection() as connection:
            return self._receipt(connection, session_id, draft_id)

    def save_feedback(self, session_id: str, text: str):
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO feedback (session_id, message_text, created_at) VALUES (?, ?, ?)",
                (session_id, text, _now()),
            )
