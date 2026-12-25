"""POST /ingest against the real feed/server.py and feed/data.json over HTTP.

Takes several seconds, because the feed's rate limit is real. Expected values come
from the data file, by applying the contract's rules in their simplest form.
"""
import importlib.util
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from app import db, feed

FEED_DIR = Path(__file__).parent.parent / "feed"


@pytest.fixture
def supplied_feed(monkeypatch):
    """Yields the feed's URL and a live log of (path, status)."""
    spec = importlib.util.spec_from_file_location("supplied_feed", FEED_DIR / "server.py")
    server_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server_module)
    server_module.DATA.update(json.loads((FEED_DIR / "data.json").read_text()))
    log = []

    class Handler(server_module.Handler):
        def log_message(self, fmt, *args):
            log.append((self.path, int(args[1])))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("FEED_API_KEY", "demo-key")
    monkeypatch.delenv("FEED_HOST_ALIAS", raising=False)
    # The feed stalls for 8 seconds once. Give up on that request sooner.
    monkeypatch.setattr(feed, "TIMEOUTS", (1, 10, 10, 10, 10, 10))
    yield f"http://127.0.0.1:{server.server_port}", log
    server.shutdown()
    server.server_close()


def check_intelligence(client, data, articles):
    """Rules that must hold for any feed, so nothing here names a sample article."""
    bodies = {a["id"]: a["body_text"] for a in articles if a["status"] == "published"}
    answers = {}
    for ticker in (company["ticker"] for company in data["companies"]):
        events = client.get(f"/companies/{ticker}/timeline").json()["events"]
        moods = client.get(f"/companies/{ticker}/sentiment").json()["articles"]
        assert events and moods
        assert [e["date"] for e in events] == sorted(e["date"] for e in events)
        # Each article supports one event, withdrawn ones none, and quotes are verbatim.
        supporting = [i for e in events for i in e["article_ids"]]
        assert sorted(supporting) == sorted(m["article_id"] for m in moods)
        assert all(m["quote"] and m["quote"] in bodies[m["article_id"]] for m in moods)
        answers[ticker] = events, moods
    return answers


def test_supplied_feed_end_to_end(client, path, supplied_feed):
    url, log = supplied_feed
    data = json.loads((FEED_DIR / "data.json").read_text())
    valid = [a for a in data["articles"]
             if a.get("headline") and a.get("body") and "/" not in a["published_at"]]
    rejected = {a["id"] for a in data["articles"] if a not in valid}
    newest = {a["id"]: a for a in sorted(valid, key=lambda a: a["version"])}

    def stored():
        with db.connect(path) as c:
            return [dict(r) for r in c.execute("SELECT * FROM articles ORDER BY id")]

    response = client.post("/ingest", json={"feed_url": url})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"stored", "rejected"}
    assert body["stored"] == len(newest)
    assert sorted(body["rejected"]) == sorted(rejected)
    first = stored()
    assert {r["id"]: (r["version"], r["status"], r["body_raw"]) for r in first} == {
        a["id"]: (a["version"], a["status"], a["body"]) for a in newest.values()}
    with db.connect(path) as c:
        assert {r["ticker"] for r in c.execute("SELECT ticker FROM companies")} == {
            c["ticker"] for c in data["companies"]}
    # The deliberate failure happened, and pagination did not start again.
    assert 500 in {status for _, status in log}
    assert [p for p, status in log if status == 200].count("/v1/news") == 1

    answers = check_intelligence(client, data, first)

    assert client.post("/ingest", json={"feed_url": url}).json() == body
    assert stored() == first
    assert check_intelligence(client, data, first) == answers

    # Two ingests in a row stay within the limit, so the feed never refuses one.
    assert 429 not in {status for _, status in log}
