"""Tests for the GDELT DOC 2.0 adapter and /ingest/gdelt endpoint (no live network)."""
import httpx
import pytest

from app import ingest, main
from app.feed import FeedError, RateLimiter
from app.gdelt import DEFAULT_COMPANIES, MAX_QUERY, GdeltClient, build_queries, tidy


def _gdelt_response(*articles):
    return httpx.Response(200, json={"articles": list(articles)})


def _item(url="https://news.example/apple-1",
          title="Apple recalls 500 laptops over battery overheating",
          seendate="20261225T143236Z", domain="news.example"):
    return {"url": url, "title": title, "seendate": seendate, "domain": domain}


class GdeltScript:
    def __init__(self, *steps):
        self.steps, self.requests, self.waits = list(steps), [], []

    def __call__(self, request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def client(self, **options):
        options.setdefault("limiter", RateLimiter(limit=1000))
        return GdeltClient(transport=httpx.MockTransport(self),
                           sleep=self.waits.append, **options)


def test_query_quotes_names_and_skips_those_already_covered():
    query, = build_queries([
        {"ticker": "AAPL", "name": "Apple Inc", "aliases": ["Apple"]},
        {"ticker": "TATAMOTORS", "name": "Tata Motors"}])
    assert query.startswith('(Apple OR "Tata Motors") (recall OR layoffs OR ')
    assert query.endswith(") sourcelang:english")
    evil, = build_queries([{"name": 'Evil") OR (x'}])
    assert evil.startswith('"Evil OR x" (recall')  # a name cannot break out of its quotes


def test_many_companies_are_split_into_short_queries():
    companies = [{"ticker": f"T{n}", "name": f"Company{n} Works"} for n in range(40)]
    queries = build_queries(companies)
    assert len(queries) > 1 and max(map(len, queries)) <= MAX_QUERY
    assert all(sum(f'"{c["name"]}"' in q for q in queries) == 1 for c in companies)
    assert all(len(q) <= MAX_QUERY for q in build_queries(DEFAULT_COMPANIES))


def test_refused_query_fails_at_once_with_the_reason():
    script = GdeltScript(httpx.Response(200, text="Your query was too short or too long.\n"))
    with script.client() as client, pytest.raises(FeedError, match="too short or too long"):
        list(client.articles())
    assert script.waits == []


def test_gdelt_client_sends_expected_params_and_translates_articles():
    script = GdeltScript(_gdelt_response(
        _item(),
        _item(url="https://news.example/msft-1",
              title="Microsoft wins 200 crore cloud order from state bank",
              seendate="20261224T091500Z", domain="reuters.com"),
    ))
    with script.client(timespan="3d", max_records=25) as client:
        companies = client.companies()
        articles = list(client.articles())

    assert companies == DEFAULT_COMPANIES
    assert len(script.requests) == 1
    params = script.requests[0].url.params
    assert params["mode"] == "artlist"
    assert params["format"] == "json"
    assert params["timespan"] == "3d"
    assert params["maxrecords"] == "25"
    assert params["sort"] == "HybridRel"
    assert len(articles) == 2
    assert articles[0]["id"].startswith("gdelt-")
    assert articles[0]["version"] == 1
    assert articles[0]["status"] == "published"
    assert articles[0]["headline"] == articles[0]["body"]
    assert articles[0]["source"] == "news.example"
    assert articles[0]["published_at"] == "2026-12-25T14:32:36+00:00"


def test_gdelt_client_handles_empty_object_response():
    script = GdeltScript(httpx.Response(200, json={}))
    with script.client() as client:
        assert list(client.articles()) == []


def test_gdelt_client_retries_temporary_failures():
    script = GdeltScript(httpx.Response(429, headers={"Retry-After": "5"}),
                         httpx.Response(503),
                         _gdelt_response(_item()))
    with script.client() as client:
        articles = list(client.articles())
    assert len(articles) == 1
    assert script.waits == [15, 30]  # more patient than the 5 seconds asked for


def test_gdelt_from_url_preserves_query_params():
    script = GdeltScript(_gdelt_response(_item()))
    url = "https://api.gdeltproject.org/api/v2/doc/doc?query=Tesla&timespan=24h&maxrecords=10"
    with GdeltClient.from_url(url, limiter=RateLimiter(limit=1000),
                              transport=httpx.MockTransport(script),
                              sleep=script.waits.append) as client:
        list(client.articles())
    params = script.requests[0].url.params
    assert (params["query"], params["timespan"], params["maxrecords"]) == ("Tesla", "24h", "10")


def test_gdelt_ingest_populates_timeline_sentiment_and_chat(path):
    script = GdeltScript(_gdelt_response(
        _item(),
        _item(url="https://news.example/bad", title="", seendate="not-a-date"),
        _item(url="", title="Missing URL"),
    ))
    with script.client() as gdelt:
        result = ingest.run(path, gdelt)

    assert result.stored == 1
    assert len(result.rejected) == 1  # empty title with url has a deterministic id

    # Re-ingesting the exact same article does not duplicate anything.
    script2 = GdeltScript(_gdelt_response(_item()))
    with script2.client() as gdelt2:
        result2 = ingest.run(path, gdelt2)
    assert result2.stored == 1

    app = main.create_app(path)
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        timeline = client.get("/companies/AAPL/timeline").json()
        assert len(timeline["events"]) == 1
        assert timeline["events"][0]["event_type"] == "recall"
        assert timeline["events"][0]["value"] == 500

        sentiment = client.get("/companies/AAPL/sentiment").json()
        assert sentiment["articles"][0]["sentiment"] == "negative"
        assert "500 laptops" in sentiment["articles"][0]["quote"]

        chat = client.post("/chat", json={"session_id": "g1",
                                          "message": "What happened to Apple?"}).json()
        assert chat["intent"] == "timeline"
        assert chat["tickers"] == ["AAPL"]


def test_gdelt_endpoint_accepts_empty_and_custom_body(client, monkeypatch):
    captured = []

    def fake_run(path, feed):
        captured.append((feed.companies(), list(feed.articles())))
        return {"stored": 1, "rejected": []}

    monkeypatch.setattr(main.ingest, "run", fake_run)
    monkeypatch.setattr(GdeltClient, "articles", lambda self: iter([_item()]))

    r1 = client.post("/ingest/gdelt")
    assert r1.status_code == 200
    assert r1.json() == {"stored": 1, "rejected": []}
    assert captured[0][0] == DEFAULT_COMPANIES

    r2 = client.post("/ingest/gdelt", json={
        "companies": [{"ticker": "ACME", "name": "Acme Corp", "aliases": []}],
        "timespan": "24h",
        "max_records": 10,
    })
    assert r2.status_code == 200
    assert captured[1][0] == [{"ticker": "ACME", "name": "Acme Corp", "aliases": []}]


def test_ingest_routes_gdelt_url_to_gdelt_client(client, monkeypatch):
    seen = []

    def fake_run(path, feed):
        seen.append(type(feed))
        return {"stored": 0, "rejected": []}

    monkeypatch.setattr(main.ingest, "run", fake_run)
    response = client.post("/ingest", json={
        "feed_url": "https://api.gdeltproject.org/api/v2/doc/doc?query=Apple&timespan=24h"
    })
    assert response.status_code == 200
    assert seen == [GdeltClient]


def test_gdelt_endpoint_returns_502_on_feed_error(client, monkeypatch):
    def fail(*_):
        raise FeedError("timeout")

    monkeypatch.setattr(main.ingest, "run", fail)
    response = client.post("/ingest/gdelt")
    assert response.status_code == 502
    assert "timeout" in response.json()["detail"]


@pytest.mark.parametrize("body", [{"timespan": "bad"}, {"max_records": 0}, {"max_records": 500}])
def test_gdelt_endpoint_validates_params(client, body):
    assert client.post("/ingest/gdelt", json=body).status_code == 422


def test_only_headlines_naming_a_company_are_kept():
    """GDELT also returns articles that mention a company somewhere in the text."""
    script = GdeltScript(_gdelt_response(
        _item(url="https://a.example/1", title="Your Christmas Day music guide, hour by hour"),
        _item(url="https://a.example/2", title="Holiday magic with apple cider doughnuts"),
        _item(url="https://a.example/3", title="Tesla recalls 900 cars over faulty brakes")))
    with script.client() as client:
        assert [a["headline"] for a in client.articles()] == ["Tesla recalls 900 cars over faulty brakes"]


@pytest.mark.parametrize("raw, clean", [
    ("Apple to pay $ 1 . 5 million , says U . S . court", "Apple to pay $ 1.5 million, says U.S. court"),
    ("What next for Tesla ?", "What next for Tesla?"), ("Up 10 , 000 units", "Up 10,000 units")])
def test_tidy_joins_split_punctuation(raw, clean):
    assert tidy(raw) == clean
