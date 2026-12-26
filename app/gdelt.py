"""Adapter for the public GDELT DOC 2.0 API (no API key required).

GDELT matches a company name anywhere in an article but returns only the headline, so most
results are about something else. Two steps keep the useful ones: the query also asks for
business words, and a headline is kept only if it names one of the companies.
"""
import hashlib
import re
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timezone

import httpx

from app.articles import parse_company
from app.feed import RateLimiter, fetch_json
from app.intelligence.companies import CompanyIndex

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_RATE_LIMIT = 1
GDELT_RATE_WINDOW = 5.1  # GDELT asks for roughly 1 request every 5 seconds
# Seconds per attempt. GDELT holds a request it refuses for about 15 seconds, and goes on
# refusing for a while, so it needs more patience than the supplied feed.
GDELT_TIMEOUTS = (20, 30, 30, 30)
GDELT_BACKOFF = 15  # 15, 30 and 60 seconds between attempts
MAX_QUERY = 230  # characters; GDELT refuses queries that are much longer
BUSINESS_TERMS = ("recall", "layoffs", "acquisition", "earnings", "revenue", "profit",
                  "contract", "antitrust", "regulator")

DEFAULT_COMPANIES = [
    # "Apple" is only an alias, because an alias that is also a word needs business context.
    {"ticker": "AAPL", "name": "Apple Inc", "aliases": ["Apple"]},
    {"ticker": "MSFT", "name": "Microsoft", "aliases": ["Microsoft Corp"]},
    {"ticker": "TSLA", "name": "Tesla", "aliases": ["Tesla Motors"]},
    {"ticker": "NVDA", "name": "Nvidia", "aliases": ["Nvidia Corp"]},
    {"ticker": "RELIANCE", "name": "Reliance Industries", "aliases": ["Reliance"]},
    {"ticker": "TATAMOTORS", "name": "Tata Motors", "aliases": []},
    {"ticker": "INFY", "name": "Infosys", "aliases": ["Infosys Ltd"]},
]

_GDELT_DATE = re.compile(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$")


class GdeltClient:
    """Reads GDELT DOC 2.0 ArtList JSON and yields records matching the feed contract."""

    def __init__(self, companies: list[dict] | None = None, query: str | None = None,
                 timespan: str = "7d", max_records: int = 250,
                 base_url: str = GDELT_URL,
                 limiter: RateLimiter | None = None,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._companies = list(companies) if companies is not None else list(DEFAULT_COMPANIES)
        self._queries = [query] if query else build_queries(self._companies)
        self._timespan = timespan
        self._max_records = max(1, min(max_records, 250))
        self._url = httpx.URL(base_url)
        self._http = httpx.Client(transport=transport)
        self._limiter = limiter or RateLimiter(GDELT_RATE_LIMIT, GDELT_RATE_WINDOW)
        self._sleep = sleep

    @classmethod
    def from_url(cls, feed_url: str, limiter: RateLimiter | None = None,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> "GdeltClient":
        """Build a client from a GDELT DOC 2.0 URL, keeping any query params provided."""
        parsed = httpx.URL(feed_url)
        params = parsed.params
        max_raw = params.get("maxrecords", "250")
        max_records = int(max_raw) if max_raw.isdigit() else 250
        return cls(
            query=params.get("query") or None,
            timespan=params.get("timespan") or "7d",
            max_records=max_records,
            base_url=str(parsed.copy_with(query=None)),
            limiter=limiter,
            transport=transport,
            sleep=sleep,
        )

    def __enter__(self) -> "GdeltClient":
        return self

    def __exit__(self, *_) -> None:
        self._http.close()

    def companies(self) -> list[dict]:
        return list(self._companies)

    def articles(self) -> Iterator[dict]:
        """Matching GDELT headlines in the article shape of the contract."""
        index = CompanyIndex(c for c in map(parse_company, self._companies) if c)
        seen = set()
        for query in self._queries:
            for item in self._search(query):
                article = _to_article(item)
                if article and article["id"] in seen:
                    continue
                seen.add(article and article["id"])
                headline = article and article["headline"]
                # A broken record goes on, so that ingestion reports it as rejected.
                if not headline or index.resolve([headline])[0].found:
                    yield article

    def _search(self, query: str) -> list:
        params = {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(self._max_records),
            "timespan": self._timespan,
            "sort": "HybridRel",  # relevance and age together
        }
        return fetch_json(self._http, self._limiter, self._sleep, str(self._url), params, _check_gdelt,
                          GDELT_TIMEOUTS, GDELT_BACKOFF, _refusal).get("articles") or []


def build_queries(companies: list[dict]) -> list[str]:
    """English business news about any of the companies, in as few queries as fit."""
    names = [re.sub(r"[^\w\s&.'-]", " ", name).strip() for company in companies
             for name in (company["name"], *company.get("aliases", ()))]
    names = list(dict.fromkeys(" ".join(name.split()) for name in names if len(name) > 2))
    # "Microsoft" also finds every "Microsoft Corp".
    names = [name for name in names if not any(
        other != name and re.search(rf"\b{re.escape(other)}\b", name, re.I) for other in names)]
    queries, batch = [], []
    for name in names:
        if batch and len(_query([*batch, name])) > MAX_QUERY:
            queries.append(_query(batch))
            batch = []
        batch.append(name)
    return [*queries, _query(batch)]


def _query(names: Sequence[str]) -> str:
    return " ".join([*([_any(names)] if names else []), _any(BUSINESS_TERMS), "sourcelang:english"])


def _any(terms: Sequence[str]) -> str:
    """GDELT accepts brackets only around two or more terms."""
    quoted = [term if re.fullmatch(r"\w+", term) else f'"{term}"' for term in terms]
    return f"({' OR '.join(quoted)})" if len(quoted) > 1 else quoted[0]


def _refusal(response: httpx.Response) -> str | None:
    """GDELT explains a query it does not accept in plain text, with status 200."""
    text = response.text.strip()
    return " ".join(text.split())[:200] if text and text[0] not in "{[<" else None


def tidy(title: str) -> str:
    """GDELT puts spaces around punctuation ("$ 1 . 5 billion , U . S .")."""
    title = re.sub(r"(?<=\d) ([.,]) (?=\d)", r"\1", title)
    title = re.sub(r"\b([A-Z]) \. (?=[A-Z] \.)", r"\1.", title)
    title = re.sub(r"\s+\|[^|]*$", "", title)  # the name of the website
    title = re.sub(r"\s+([.,:;!?%])", r"\1", title)
    return " ".join(title.split())


def _check_gdelt(body: object) -> bool:
    """GDELT returns {"articles": [...]} or {} when no articles matched."""
    if not isinstance(body, dict):
        return False
    articles = body.get("articles")
    return articles is None or isinstance(articles, list)


def _to_article(item: object) -> dict | None:
    if not isinstance(item, dict):
        return None
    url = item.get("url")
    title = tidy(item["title"]) if isinstance(item.get("title"), str) else None
    domain = item.get("domain")
    article_id = (f"gdelt-{hashlib.sha256(url.encode()).hexdigest()[:16]}"
                  if isinstance(url, str) and url.strip() else None)
    return {
        "id": article_id,
        "version": 1,
        "status": "published",
        "headline": title,
        # GDELT ArtList returns headlines and metadata without body text; using the
        # title as body lets the intelligence rules extract events, tone and verbatim quotes.
        "body": title,
        "source": domain if isinstance(domain, str) and domain.strip() else None,
        "published_at": _iso_date(item.get("seendate")),
    }


def _iso_date(value: object) -> object:
    """Convert GDELT's YYYYMMDDTHHMMSSZ timestamp to ISO 8601."""
    if not isinstance(value, str):
        return value
    match = _GDELT_DATE.match(value.strip())
    if not match:
        return value
    parts = [int(group) for group in match.groups()]
    try:
        return datetime(*parts, tzinfo=timezone.utc).isoformat()
    except ValueError:
        return value
