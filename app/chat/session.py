"""What is remembered for one session_id, stored in the sessions table."""
import json
import sqlite3
from dataclasses import dataclass, field


@dataclass
class Session:
    session_id: str
    tickers: list[str] = field(default_factory=list)  # companies last talked about
    intent: str | None = None                         # the last question answered
    # A question we asked and are waiting on; it is valid for one message only:
    # {"type": "delete", "pairs": [[article_id, ticker], ...]} or
    # {"type": "choose", "intent": ..., "candidates": [...], "known": [...], "text": ...}
    # where no candidates means that any company is a valid answer.
    # After an answer it is {"type": "shown", "ids": [...]}, so that "tell me more" and
    # "delete that" in the next message mean those articles.
    pending: dict | None = None


def load(connection: sqlite3.Connection, session_id: str) -> Session:
    row = connection.execute("SELECT * FROM sessions WHERE session_id = ?",
                             (session_id,)).fetchone()
    if row is None:
        return Session(session_id)
    return Session(session_id, json.loads(row["last_tickers"]), row["last_intent"],
                   json.loads(row["pending_action"]) if row["pending_action"] else None)


def save(connection: sqlite3.Connection, session: Session) -> None:
    connection.execute(
        "INSERT OR REPLACE INTO sessions (session_id, last_tickers, last_intent, pending_action)"
        " VALUES (?, ?, ?, ?)",
        (session.session_id, json.dumps(session.tickers), session.intent,
         json.dumps(session.pending) if session.pending else None))
