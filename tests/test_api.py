"""Every endpoint returns the shape in API_CONTRACT.md."""
import pytest

from app import db


def test_reset_empties_every_table(client, seeded):
    with db.connect(seeded) as c:
        tables = {r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert tables == set(db.TABLES)  # a new table cannot be forgotten by reset
        assert all(c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables)

    response = client.post("/reset")

    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    with db.connect(seeded) as c:
        assert not any(c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables)


def test_timeline_shape(client, seeded):
    response = client.get("/companies/AAAA/timeline")
    assert response.json() == {"ticker": "AAAA", "events": [
        {"event_type": "recall", "status": "confirmed", "value": 500,
         "date": "2026-01-02", "article_ids": ["x1"]}]}


def test_sentiment_shape(client, seeded):
    assert client.get("/companies/BBBB/sentiment").json() == {
        "ticker": "BBBB",
        "articles": [{"article_id": "x1", "sentiment": "negative", "quote": "b"}]}


@pytest.mark.parametrize("kind, key", [("timeline", "events"), ("sentiment", "articles")])
def test_unknown_ticker_uses_the_documented_shape(client, kind, key):
    response = client.get(f"/companies/NOPE/{kind}")
    assert (response.status_code, response.json()) == (200, {"ticker": "NOPE", key: []})


def test_ingest_shape(client):
    body = client.post("/ingest", json={"feed_url": "http://localhost:9000"}).json()
    assert body == {"stored": 0, "rejected": []}


def test_chat_shape(client):
    body = client.post("/chat", json={"session_id": "s1", "message": "hello"}).json()
    assert set(body) == {"intent", "tickers", "reply", "article_ids", "needs_confirmation"}
    assert body["intent"] == "clarify"


def test_chat_rejects_a_missing_message(client):
    assert client.post("/chat", json={"session_id": "s1"}).status_code == 422
