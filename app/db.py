"""SQLite storage: the schema, connections, and the reads and writes on it.

Articles and mentions are the source of truth. Events are derived from them and
can always be rebuilt, so a correction or withdrawal needs no undo logic.
"""
import json
import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path

from app.articles import Article, Company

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
-- An event the same article reports besides the main one. Most articles have none.
CREATE TABLE IF NOT EXISTS second_events (
    article_id TEXT NOT NULL,
    ticker     TEXT NOT NULL,
    event_type TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('confirmed', 'rumour', 'denied')),
    value      REAL,
    quote      TEXT NOT NULL,
    PRIMARY KEY (article_id, ticker),
    FOREIGN KEY (article_id, ticker) REFERENCES mentions(article_id, ticker) ON DELETE CASCADE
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
TABLES = ("event_articles", "events", "second_events", "mentions", "deletions", "sessions",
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


def save_companies(connection: sqlite3.Connection, companies: Iterable[Company]) -> None:
    connection.executemany(
        """INSERT INTO companies (ticker, name, aliases) VALUES (?, ?, ?)
           ON CONFLICT (ticker) DO UPDATE SET name = excluded.name,
                                              aliases = excluded.aliases""",
        [(c.ticker, c.name, json.dumps(c.aliases)) for c in companies])


def save_articles(connection: sqlite3.Connection, articles: Iterable[Article]) -> None:
    """Insert new articles and replace older versions; tombstones are not touched.

    This is an upsert because INSERT OR REPLACE deletes the old row first, which
    would cascade to its mentions.
    """
    connection.executemany(
        """INSERT INTO articles (id, version, status, headline, body_raw, body_text,
                                 source, published_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (id) DO UPDATE SET
               version = excluded.version, status = excluded.status,
               headline = excluded.headline, body_raw = excluded.body_raw,
               body_text = excluded.body_text, source = excluded.source,
               published_at = excluded.published_at
           WHERE excluded.version > articles.version""", articles)


def companies(connection: sqlite3.Connection) -> list[Company]:
    return [Company(row["ticker"], row["name"], json.loads(row["aliases"]))
            for row in connection.execute("SELECT * FROM companies ORDER BY ticker")]


def published_articles(connection: sqlite3.Connection) -> list[tuple[str, str, str]]:
    return [tuple(row) for row in connection.execute(
        "SELECT id, headline, body_text FROM articles WHERE status = 'published'")]


def deleted_pairs(connection: sqlite3.Connection) -> set[tuple[str, str]]:
    return {tuple(row) for row in connection.execute("SELECT article_id, ticker FROM deletions")}


def replace_mentions(connection: sqlite3.Connection, rows: Iterable[tuple]) -> None:
    """Rows follow the column order of the mentions table, then the second event or None."""
    connection.execute("DELETE FROM mentions")  # takes the second events with it
    for *mention, second in rows:
        connection.execute("INSERT INTO mentions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", mention)
        if second:
            connection.execute("INSERT INTO second_events VALUES (?, ?, ?, ?, ?, ?)",
                               (*mention[:2], *second))


def owners(connection: sqlite3.Connection, article_ids: Iterable[str]) -> dict[str, list[str]]:
    """The companies each article is visible for, matching ids without regard to case."""
    found: dict[str, list[str]] = {}
    for wanted in article_ids:
        for row in connection.execute(
                """SELECT m.article_id, m.ticker FROM mentions m
                   JOIN articles a ON a.id = m.article_id
                   WHERE a.id = ? COLLATE NOCASE AND a.status = 'published'
                     AND NOT EXISTS (SELECT 1 FROM deletions d
                                     WHERE d.article_id = a.id AND d.ticker = m.ticker)
                   ORDER BY m.ticker""", (wanted,)):
            found.setdefault(row["article_id"], []).append(row["ticker"])
    return found


def delete_pairs(connection: sqlite3.Connection, pairs: Iterable[tuple[str, str]]) -> None:
    """Hide each article from one company, until /reset. Its events need rebuilding."""
    pairs = list(pairs)
    connection.executemany("INSERT OR IGNORE INTO deletions VALUES (?, ?)", pairs)
    connection.executemany("DELETE FROM mentions WHERE article_id = ? AND ticker = ?", pairs)


def replace_events(connection: sqlite3.Connection, ticker: str, events: Iterable) -> None:
    connection.execute("DELETE FROM events WHERE ticker = ?", (ticker,))
    for event in events:
        event_id = connection.execute(
            "INSERT INTO events (ticker, event_type, status, value, date)"
            " VALUES (?, ?, ?, ?, ?)",
            (ticker, event.event_type, event.status, event.value, event.date)).lastrowid
        connection.executemany("INSERT INTO event_articles VALUES (?, ?)",
                               [(event_id, article_id) for article_id in event.article_ids])


# Whether article `a` may be shown for company :ticker. Every query that returns
# articles or events must use this, so that no endpoint can forget a deletion.
VISIBLE = """a.status = 'published'
             AND NOT EXISTS (SELECT 1 FROM deletions d
                             WHERE d.article_id = a.id AND d.ticker = :ticker)"""


def visible_mentions(connection: sqlite3.Connection, ticker: str) -> list[sqlite3.Row]:
    return connection.execute(
        f"""SELECT m.*, a.published_at, a.headline, a.body_text, a.source,
                   (SELECT COUNT(*) FROM (  -- a deleted company is still in the text
                        SELECT ticker FROM mentions WHERE article_id = a.id
                        UNION SELECT ticker FROM deletions WHERE article_id = a.id)) AS companies
            FROM mentions m JOIN articles a ON a.id = m.article_id
            WHERE m.ticker = :ticker AND {VISIBLE}""", {"ticker": ticker}).fetchall()


def second_events(connection: sqlite3.Connection, ticker: str) -> list[sqlite3.Row]:
    return connection.execute(
        f"""SELECT s.*, a.published_at
            FROM second_events s JOIN articles a ON a.id = s.article_id
            WHERE s.ticker = :ticker AND {VISIBLE}""", {"ticker": ticker}).fetchall()


def timeline(connection: sqlite3.Connection, ticker: str) -> list[dict]:
    """Events with at least one visible article; the others have no support left."""
    rows = connection.execute(
        f"""SELECT e.id, e.event_type, e.status, e.value, e.date, a.id AS article_id
            FROM events e
            JOIN event_articles ea ON ea.event_id = e.id
            JOIN articles a ON a.id = ea.article_id
            WHERE e.ticker = :ticker AND {VISIBLE}
            ORDER BY e.date, e.id, a.id""", {"ticker": ticker})
    events: dict[int, dict] = {}
    for row in rows:
        event = events.setdefault(row["id"], {
            "event_type": row["event_type"], "status": row["status"],
            "value": _whole(row["value"]), "date": row["date"], "article_ids": []})
        event["article_ids"].append(row["article_id"])
    return list(events.values())


def _whole(value: float | None) -> float | int | None:
    """SQLite returns 500.0 for a REAL column; the contract shows 500."""
    return int(value) if value is not None and value.is_integer() else value


def sentiment(connection: sqlite3.Connection, ticker: str) -> list[dict]:
    rows = connection.execute(
        f"""SELECT m.article_id, m.sentiment, m.quote
            FROM mentions m JOIN articles a ON a.id = m.article_id
            WHERE m.ticker = :ticker AND {VISIBLE}
            ORDER BY a.published_at, a.id""", {"ticker": ticker})
    return [dict(row) for row in rows]
