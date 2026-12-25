"""Version rules and storage, using a fake feed with invented records."""
import pytest

from app import db, ingest, main
from app.feed import FeedError


def record(article_id="a1", version=1, **changes):
    return {"id": article_id, "version": version, "status": "published",
            "headline": f"h{version}", "body": f"b{version}", "source": "s",
            "published_at": "2026-01-02T09:30:00+05:30", **changes}


class FakeFeed:
    def __init__(self, *records, companies=(), error=None):
        self.records, self.error = records, error
        self.company_records = list(companies)

    def companies(self):
        return self.company_records

    def articles(self):
        yield from self.records
        if self.error:
            raise self.error


def run(path, *records, **options):
    result = ingest.run(path, FakeFeed(*records, **options))
    return result.stored, result.rejected


def rows(path, table="articles"):
    with db.connect(path) as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]


def versions(path):
    return {r["id"]: r["version"] for r in rows(path)}


def test_article_and_company_are_stored(path):
    result = run(path, record(body="<p>x &amp; y</p>"),
                 companies=[{"ticker": "AAAA", "name": "Alpha", "aliases": ["Al"]}, "junk"])
    assert result == (1, [])
    assert rows(path) == [{
        "id": "a1", "version": 1, "status": "published", "headline": "h1",
        "body_raw": "<p>x &amp; y</p>", "body_text": "x & y", "source": "s",
        "published_at": "2026-01-02T09:30:00+05:30"}]
    assert rows(path, "companies") == [
        {"ticker": "AAAA", "name": "Alpha", "aliases": '["Al"]'}]


def test_invalid_records_are_reported_once_and_do_not_stop_the_run(path):
    no_body = record("bad")
    del no_body["body"]
    assert run(path, no_body, no_body, None, {"version": 1}, record("good")) == (1, ["bad"])
    assert versions(path) == {"good": 1}


@pytest.mark.parametrize("order", [(1, 2, 3), (3, 2, 1), (2, 3, 2)])
def test_highest_version_wins_in_any_order(path, order):
    assert run(path, *(record(version=v) for v in order)) == (1, [])
    assert [(r["version"], r["body_text"]) for r in rows(path)] == [(3, "b3")]


@pytest.mark.parametrize("bad", [{"headline": ""}, {"body": None},
                                 {"published_at": "05/11/2026"}])
@pytest.mark.parametrize("newest_first", [True, False])
def test_invalid_newer_version_keeps_the_valid_older_one(path, bad, newest_first):
    records = [record(version=1), record(version=2, **bad)]
    assert run(path, *(records[::-1] if newest_first else records)) == (1, ["a1"])
    assert versions(path) == {"a1": 1}


def test_version_rules_also_hold_between_runs(path):
    run(path, record(version=2))
    run(path, record(version=1))
    assert versions(path) == {"a1": 2}
    run(path, record(version=3, headline=""))
    assert versions(path) == {"a1": 2}
    run(path, record(version=4))
    assert versions(path) == {"a1": 4}


@pytest.mark.parametrize("same_run", [True, False])
def test_withdrawal_replaces_the_published_version(path, same_run):
    old, withdrawn = record(version=1), record(version=2, status="withdrawn")
    if same_run:
        run(path, withdrawn, old)
    else:
        run(path, old)
        run(path, withdrawn)
        run(path, old)  # an old copy cannot bring it back
    assert [(r["version"], r["status"]) for r in rows(path)] == [(2, "withdrawn")]


def test_repeated_ingestion_changes_nothing(path):
    feed = [record("a1"), record("a2"), record("a1", 2), record("bad", body="")]
    first = run(path, *feed)
    stored = rows(path)
    assert run(path, *feed) == first == (2, ["bad"])
    assert rows(path) == stored


def test_tombstones_survive_ingestion_and_hide_new_mentions(seeded):
    before = rows(seeded, "deletions")  # ('old', 'AAAA')
    body = "Alpha Test and Beta Test recalled 500 units."
    run(seeded, record("x1", 2, body=body), record("old", body=body))
    assert rows(seeded, "deletions") == before
    assert [(r["article_id"], r["ticker"]) for r in rows(seeded, "mentions")] == [
        ("old", "BBBB"), ("x1", "AAAA"), ("x1", "BBBB")]


def test_feed_failure_part_way_stores_nothing(path):
    with pytest.raises(FeedError):
        run(path, record(), error=FeedError("page 2"),
            companies=[{"ticker": "AAAA", "name": "Alpha", "aliases": []}])
    assert rows(path) == rows(path, "companies") == []


def test_data_survives_a_restart(path):
    run(path, record())
    db.init(path)
    assert versions(path) == {"a1": 1}


def test_unreadable_feed_gives_502(client, monkeypatch):
    def fail(*_):
        raise FeedError("/v1/news returned HTTP 401")
    monkeypatch.setattr(main.ingest, "run", fail)
    response = client.post("/ingest", json={"feed_url": "http://localhost:1"})
    assert response.status_code == 502
    assert "401" in response.json()["detail"]


@pytest.mark.parametrize("url", ["", "localhost:9000", "file:///etc/passwd"])
def test_bad_feed_url_gives_422(client, url):
    assert client.post("/ingest", json={"feed_url": url}).status_code == 422
