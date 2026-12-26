import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import create_app


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "test.db"
    db.init(file)
    return file


@pytest.fixture
def client(path):
    with TestClient(create_app(path)) as test_client:
        yield test_client


@pytest.fixture
def seeded(path):
    """One article shared by two invented companies, with a row in every table."""
    with db.connect(path) as c:
        c.executemany("INSERT INTO companies VALUES (?, ?, '[]')",
                      [("AAAA", "Alpha Test"), ("BBBB", "Beta Test")])
        c.execute("INSERT INTO articles VALUES ('x1', 1, 'published', 'h', 'b', 'b', 's',"
                  " '2026-01-02T09:00:00+05:30')")
        for ticker, mood in (("AAAA", "positive"), ("BBBB", "negative")):
            c.execute("INSERT INTO mentions VALUES"
                      " ('x1', ?, 'recall', 'confirmed', 500, 0, ?, 'b')", (ticker, mood))
            event = c.execute("INSERT INTO events (ticker, event_type, status, value, date)"
                              " VALUES (?, 'recall', 'confirmed', 500, '2026-01-02')", (ticker,))
            c.execute("INSERT INTO event_articles VALUES (?, 'x1')", (event.lastrowid,))
        c.execute("INSERT INTO second_events VALUES ('x1', 'AAAA', 'fire', 'confirmed', NULL, 'b')")
        c.execute("INSERT INTO deletions VALUES ('old', 'AAAA')")
        c.execute("INSERT INTO sessions (session_id) VALUES ('s1')")
    return path
