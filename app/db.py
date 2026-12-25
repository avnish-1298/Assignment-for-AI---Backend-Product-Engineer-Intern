"""SQLite storage: the schema, connections, and the reads the API needs.

Articles and mentions are the source of truth. Events are derived from them and
can always be rebuilt, so a correction or withdrawal needs no undo logic.
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    ticker  TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]'          -- JSON list
);
CREATE TABLE IF NOT EXISTS articles (
    id           TEXT PRIMARY KEY,
    version      INTEGER NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('published', 'withdrawn')),
    headline     TEXT NOT NULL,
    body_raw     TEXT NOT NULL,                 -- as received
    body_text    TEXT NOT NULL,                 -- tags removed, entities decoded
    source       TEXT,
    published_at TEXT NOT NULL
);
-- What one article says about one company.
CREATE TABLE IF NOT EXISTS mentions (
    article_id    TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    ticker        TEXT NOT NULL REFERENCES companies(ticker) ON DELETE CASCADE,
    event_type    TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('confirmed', 'rumour', 'denied')),
    value         REAL,
    is_correction INTEGER NOT NULL DEFAULT 0,
    sentiment     TEXT NOT NULL
                  CHECK (sentiment IN ('positive', 'negative', 'neutral', 'mixed')),
    quote         TEXT NOT NULL,
    PRIMARY KEY (article_id, ticker)
);
CREATE INDEX IF NOT EXISTS mentions_by_ticker ON mentions(ticker);
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY,
    ticker     TEXT NOT NULL REFERENCES companies(ticker) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('confirmed', 'rumour', 'denied')),
    value      REAL,
    date       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_ticker ON events(ticker, date);
CREATE TABLE IF NOT EXISTS event_articles (
    event_id   INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    PRIMARY KEY (event_id, article_id)
);
-- Tombstones. One row hides one article from one company until /reset, so a
-- shared article stays visible for its other companies. There are deliberately
-- no foreign keys: a tombstone must outlive the rows it hides.
CREATE TABLE IF NOT EXISTS deletions (
    article_id TEXT NOT NULL,
    ticker     TEXT NOT NULL,
    PRIMARY KEY (article_id, ticker)
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id     TEXT PRIMARY KEY,
    last_tickers   TEXT NOT NULL DEFAULT '[]',  -- JSON list
    last_intent    TEXT,
    pending_action TEXT                         -- JSON, or NULL
);
"""

# Children come before parents, so foreign keys hold at every step.
TABLES = ("event_articles", "events", "mentions", "deletions", "sessions",
          "articles", "companies")


@contextmanager
def connect(path: Path):
    """One connection per request: commit on success, roll back on error."""
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(SCHEMA)


def reset(connection: sqlite3.Connection) -> None:
    """Empty every table in one transaction, tombstones and sessions included."""
    for table in TABLES:
        connection.execute(f"DELETE FROM {table}")


def timeline(connection: sqlite3.Connection, ticker: str) -> list[dict]:
    events = []
    for row in connection.execute(
            "SELECT * FROM events WHERE ticker = ? ORDER BY date, id", (ticker,)):
        article_ids = [r["article_id"] for r in connection.execute(
            "SELECT article_id FROM event_articles WHERE event_id = ? ORDER BY article_id",
            (row["id"],))]
        events.append({"event_type": row["event_type"], "status": row["status"],
                       "value": row["value"], "date": row["date"],
                       "article_ids": article_ids})
    return events


def sentiment(connection: sqlite3.Connection, ticker: str) -> list[dict]:
    """Withdrawn and deleted articles are filtered here as well as at ingest."""
    rows = connection.execute(
        """SELECT m.article_id, m.sentiment, m.quote
           FROM mentions m JOIN articles a ON a.id = m.article_id
           WHERE m.ticker = ? AND a.status = 'published'
             AND NOT EXISTS (SELECT 1 FROM deletions d
                             WHERE d.article_id = m.article_id AND d.ticker = m.ticker)
           ORDER BY a.published_at, a.id""", (ticker,))
    return [dict(row) for row in rows]
