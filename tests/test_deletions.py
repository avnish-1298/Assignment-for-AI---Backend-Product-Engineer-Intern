"""A deleted article-company pair stays hidden on every endpoint until /reset."""
import pytest
from test_ingest import FakeFeed, record

from app import db, ingest


def story(*tickers):
    """Text that supports the association, since ingestion derives it from the text."""
    return f"{' and '.join(tickers)} recalled 5 units."


def associate(path, article_id, *tickers, event_id=None):
    """Store an article with a mention and an event for each company."""
    body = story(*tickers)
    with db.connect(path) as c:
        c.execute("INSERT OR IGNORE INTO articles VALUES (?, 1, 'published', 'h', ?, ?,"
                  " 's', '2026-01-02T09:00:00+05:30')", (article_id, body, body))
        for ticker in tickers:
            c.execute("INSERT OR IGNORE INTO companies VALUES (?, ?, '[]')", (ticker, ticker))
            c.execute("INSERT INTO mentions VALUES (?, ?, 'recall', 'confirmed', 5, 0,"
                      " 'neutral', 'b')", (article_id, ticker))
            event = event_id or c.execute(
                "INSERT INTO events (ticker, event_type, status, value, date)"
                " VALUES (?, 'recall', 'confirmed', 5, '2026-01-02')", (ticker,)).lastrowid
            c.execute("INSERT INTO event_articles VALUES (?, ?)", (event, article_id))
    return event


def delete(path, article_id, ticker):
    with db.connect(path) as c:
        c.execute("INSERT INTO deletions VALUES (?, ?)", (article_id, ticker))


def shown(client, ticker):
    """Article ids on the timeline (one list per event) and in sentiment."""
    events = client.get(f"/companies/{ticker}/timeline").json()["events"]
    articles = client.get(f"/companies/{ticker}/sentiment").json()["articles"]
    return [e["article_ids"] for e in events], [a["article_id"] for a in articles]


def test_deletion_hides_the_article_everywhere_for_one_company_only(client, path):
    associate(path, "x1", "AAAA", "BBBB")
    assert shown(client, "AAAA") == shown(client, "BBBB") == ([["x1"]], ["x1"])
    delete(path, "x1", "AAAA")
    assert shown(client, "AAAA") == ([], [])
    assert shown(client, "BBBB") == ([["x1"]], ["x1"])


def test_event_keeps_its_remaining_articles(client, path):
    event = associate(path, "x1", "AAAA")
    associate(path, "x2", "AAAA", event_id=event)
    assert shown(client, "AAAA") == ([["x1", "x2"]], ["x1", "x2"])
    delete(path, "x1", "AAAA")
    assert shown(client, "AAAA") == ([["x2"]], ["x2"])


@pytest.mark.parametrize("version", [1, 2])
def test_ingesting_again_does_not_restore_a_deletion(client, path, version):
    associate(path, "x1", "AAAA", "BBBB")
    delete(path, "x1", "AAAA")
    for _ in range(2):
        ingest.run(path, FakeFeed(record("x1", version, body=story("AAAA", "BBBB"))))
    assert shown(client, "AAAA") == ([], [])
    assert shown(client, "BBBB") == ([["x1"]], ["x1"])


def test_reset_clears_deletions(client, path):
    associate(path, "x1", "AAAA")
    delete(path, "x1", "AAAA")
    client.post("/reset")
    with db.connect(path) as c:
        assert c.execute("SELECT COUNT(*) FROM deletions").fetchone()[0] == 0
    associate(path, "x1", "AAAA")
    assert shown(client, "AAAA") == ([["x1"]], ["x1"])


def test_withdrawn_article_is_hidden_everywhere(client, path):
    associate(path, "x1", "AAAA")
    ingest.run(path, FakeFeed(record("x1", 2, status="withdrawn")))
    assert shown(client, "AAAA") == ([], [])
