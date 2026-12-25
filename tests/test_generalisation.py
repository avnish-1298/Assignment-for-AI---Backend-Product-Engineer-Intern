"""Unfamiliar companies, articles and feeds go through the same code as the supplied ones."""
import importlib.util
import json
import re
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "evals"))
import run_generalisation as general  # noqa: E402

from app import db, feed, ingest  # noqa: E402

SUPPLIED = json.loads((ROOT / "feed" / "data.json").read_text())
SECOND = general.FEED


def params(cases):
    return [pytest.param(c, id=c["id"]) for c in cases]


@pytest.mark.parametrize("case", params(general.CASES["cases"]))
def test_article_case(case):
    assert general.run_case(case).failures == []


@pytest.mark.parametrize("conversation", params(general.CHATS))
def test_conversation(conversation):
    assert general.run_chat(conversation).failures == []


def snapshot(path):
    """Everything stored, except event numbers, which change when events are rebuilt."""
    with db.connect(path) as c:
        tables = {t: sorted(map(tuple, c.execute(f"SELECT * FROM {t}")), key=repr)
                  for t in ("companies", "articles", "mentions", "deletions")}
        tables["events"] = {row["ticker"]: db.timeline(c, row["ticker"])
                            for row in c.execute("SELECT ticker FROM companies").fetchall()}
    return tables


def answers(client, companies):
    return {c["ticker"]: [client.get(f"/companies/{c['ticker']}/timeline").json()["events"],
                          client.get(f"/companies/{c['ticker']}/sentiment").json()["articles"]]
            for c in companies}


def load(path, articles, companies=SECOND["companies"]):
    return ingest.run(path, general.ListFeed(companies, articles))


@pytest.fixture
def second_feed(monkeypatch):
    """The supplied server, with all its faults, serving the second data file."""
    spec = importlib.util.spec_from_file_location("second_feed", ROOT / "feed" / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.DATA.update(SECOND)
    log = []

    class Handler(module.Handler):
        def log_message(self, fmt, *args):
            log.append((self.path, int(args[1])))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("FEED_API_KEY", "demo-key")
    monkeypatch.delenv("FEED_HOST_ALIAS", raising=False)
    monkeypatch.setattr(feed, "TIMEOUTS", (1, 10, 10, 10, 10, 10))
    yield f"http://127.0.0.1:{server.server_port}", log
    server.shutdown()
    server.server_close()


def test_second_feed_over_http(client, path, second_feed):
    url, log = second_feed
    first = client.post("/ingest", json={"feed_url": url})
    assert first.status_code == 200
    assert sorted(first.json()["rejected"]) == general.FEED_EXPECTED["rejected"]
    pages = {p for p, status in log if status == 200 and p.startswith("/v1/news")}
    assert len(pages) == 5
    score = general.score_articles(client, path, SECOND["companies"], general.FEED_EXPECTED["expect"])
    assert score.failures == []

    before = snapshot(path)
    assert client.post("/ingest", json={"feed_url": url}).json() == first.json()
    assert snapshot(path) == before
    assert 429 not in {status for _, status in log}


def test_second_feed_shares_nothing_with_the_supplied_one():
    def names(data):
        return {x.lower() for c in data["companies"] for x in (c["ticker"], c["name"], *c["aliases"])}
    assert not names(SUPPLIED) & names(SECOND)
    assert not {a.get("id") for a in SUPPLIED["articles"]} & {a.get("id") for a in SECOND["articles"]}


def test_application_code_names_no_company_or_article():
    code = "\n".join(p.read_text() for p in (ROOT / "app").rglob("*.py"))
    words = {x for data in (SUPPLIED, SECOND, general.CASES) for c in data["companies"]
             for x in (c["ticker"], c["name"], c["name"].split()[0])}
    words |= {a["id"] for data in (SUPPLIED, SECOND) for a in data["articles"]}
    assert [w for w in words if re.search(rf"\b{re.escape(w)}\b", code)] == []


def test_renaming_every_company_changes_nothing_else(client, path):
    """The supplied feed under new names, tickers and ids gives the same answers."""
    syllables = ["Bexorin", "Cadumel", "Fylgora", "Hestrova", "Jorvane", "Wumbalt"]
    firsts = list(dict.fromkeys(c["name"].split()[0] for c in SUPPLIED["companies"]))
    renames = dict(zip(firsts, syllables, strict=False))
    assert len(renames) == len(firsts)
    renames |= {c["ticker"]: f"X{n}Q" for n, c in enumerate(SUPPLIED["companies"])}
    renames |= {a["id"]: f"zz-{a['id'][1:]}" for a in SUPPLIED["articles"]}
    pattern = re.compile(rf"\b(?:{'|'.join(renames)})\b")

    def rename(value):
        return json.loads(pattern.sub(lambda m: renames[m.group()], json.dumps(value)))
    load(path, SUPPLIED["articles"], SUPPLIED["companies"])
    original = answers(client, SUPPLIED["companies"])
    client.post("/reset")
    renamed = rename(SUPPLIED)
    load(path, renamed["articles"], renamed["companies"])
    assert answers(client, renamed["companies"]) == rename(original)


def test_a_new_company_and_alias_need_only_new_data(client, path):
    load(path, SECOND["articles"])
    article = {**SECOND["articles"][0], "id": "new-1", "headline": "Tyre maker wins",
               "body": "Ostrava Glass won an order worth 44 crore. OGL expects more orders."}
    second = {**article, "id": "new-2", "body": "OGL laid off 25 workers."}

    def ask(message):
        return client.post("/chat", json={"session_id": "s", "message": message}).json()
    assert ask("What happened to Ostrava Glass?")["intent"] == "out_of_scope"
    company = {"ticker": "OSTG", "name": "Ostrava Glass", "aliases": []}
    load(path, [article, second], [company])
    assert ask("What happened to Ostrava Glass?")["article_ids"] == ["new-1"]
    load(path, [article, second], [{**company, "aliases": ["OGL"]}])
    assert sorted(ask("OGL news")["article_ids"]) == ["new-1", "new-2"]


def test_correction_and_withdrawal_arriving_later_rebuild_events(client, path):
    late = [a for a in SECOND["articles"] if a["id"] == "mw-303" or a.get("status") == "withdrawn"]
    early = [a for a in SECOND["articles"] if a not in late]

    def events(ticker):
        return {e["event_type"]: (e["value"], e["article_ids"]) for e in
                client.get(f"/companies/{ticker}/timeline").json()["events"]}
    load(path, early)
    assert events("KAVR")["recall"] == (30000, ["mw-302"])
    assert events("GULM")["layoffs"] == (200, ["mw-313"])
    load(path, late)
    assert events("KAVR")["recall"] == (13000, ["mw-302", "mw-303"])
    assert "layoffs" not in events("GULM")
    with db.connect(path) as c:
        assert not c.execute("SELECT 1 FROM mentions WHERE article_id = 'mw-313'").fetchall()
