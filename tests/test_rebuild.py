"""Derived data in the database: always consistent with the visible articles."""
import pytest
from test_deletions import delete, shown
from test_ingest import FakeFeed, record, rows

from app import db, ingest
from app.intelligence import rebuild

COMPANIES = [{"ticker": "FALC", "name": "Falcon Steel", "aliases": ["Falcon"]}]
FIRST = record("a", body="Falcon Steel recalled 500 units.")
FIXED = record("b", headline="Correction", published_at="2026-01-03T09:30:00+05:30",
               body="Correction: Falcon Steel recalled 700 units, not 500.")


def load(path, *records, companies=COMPANIES):
    ingest.run(path, FakeFeed(*records, companies=companies))


def values(client):
    return [e["value"] for e in client.get("/companies/FALC/timeline").json()["events"]]


def test_deleting_a_correction_restores_the_original_figure(client, path):
    load(path, FIRST, FIXED)
    assert values(client) == [700]
    delete(path, "b", "FALC")
    with db.connect(path) as c:
        rebuild.rebuild_events(c, ["FALC"])
    assert values(client) == [500]
    load(path, FIRST, FIXED)
    assert values(client) == [500]


def test_withdrawing_a_correction_restores_the_original_figure(client, path):
    load(path, FIRST, FIXED)
    load(path, {**FIXED, "version": 2, "status": "withdrawn"})
    assert values(client) == [500]
    assert shown(client, "FALC") == ([["a"]], ["a"])


def test_a_newer_version_replaces_what_the_old_one_said(client, path):
    load(path, FIRST)
    load(path, {**FIRST, "version": 2, "body": "Falcon Steel recalled 650 units."})
    assert values(client) == [650]


def test_a_new_company_can_make_an_alias_ambiguous(client, path):
    story = record("a", body="Falcon recalled 500 units.")
    load(path, story)
    assert values(client) == [500]
    load(path, story, companies=[{"ticker": "FAIR", "name": "Falcon Air", "aliases": ["Falcon"]}])
    assert values(client) == []


def test_repeated_ingestion_gives_identical_answers(client, path):
    load(path, FIRST, FIXED)
    before = rows(path, "mentions"), shown(client, "FALC")
    load(path, FIXED, FIRST)
    assert (rows(path, "mentions"), shown(client, "FALC")) == before


def test_failure_while_deriving_leaves_the_old_data(client, path, monkeypatch):
    load(path, FIRST)
    before = rows(path), rows(path, "mentions"), rows(path, "events")

    def fail(*_):
        raise RuntimeError("bug")
    monkeypatch.setattr(rebuild, "consolidate", fail)
    with pytest.raises(RuntimeError):
        load(path, FIXED)
    assert (rows(path), rows(path, "mentions"), rows(path, "events")) == before


def test_whole_numbers_are_returned_as_integers(client, path):
    load(path, FIRST)
    assert '"value":500,' in client.get("/companies/FALC/timeline").text
