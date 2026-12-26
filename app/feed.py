"""HTTP client for the news feed: authentication, pagination, pacing and retries.

It checks the shape of a page, not of the articles in it (see articles.py).
"""
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

log = logging.getLogger(__name__)

# Seconds to wait for each attempt, so the length is also the number of attempts.
# It starts short because a stalled request often works when repeated, then grows
# so that a feed which is always slow can still be read.
TIMEOUTS = (5, 10, 15, 15, 15, 15)
BACKOFF = 0.5            # doubles after every failed attempt
MAX_RETRY_AFTER = 60     # never let the feed park a request for longer than this

# The feed allows 4 requests in any 2 seconds, company lookups included. It counts
# arrivals and we count departures, so a small margin covers uneven network delay.
RATE_LIMIT = 4
RATE_WINDOW = 2.1

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class FeedError(Exception):
    """The feed could not be read completely."""


class _Retry(Exception):
    """A temporary failure. `wait` is the delay the feed asked for, if any."""

    def __init__(self, reason: str, wait: float = 0):
        super().__init__(reason)
        self.wait = wait


class RateLimiter:
    """Allows at most `limit` request starts in any rolling `window` seconds.

    Share one between clients: the feed counts all of our requests together.
    """

    def __init__(self, limit: int = RATE_LIMIT, window: float = RATE_WINDOW,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self._starts: deque[float] = deque(maxlen=limit)  # only the latest matter
        self._window, self._clock, self._sleep = window, clock, sleep
        self._lock = threading.Lock()

    def wait(self) -> None:
        """Block until a request may start, and count it."""
        with self._lock:  # held while sleeping, so other threads queue behind
            if len(self._starts) == self._starts.maxlen:
                delay = self._starts[0] + self._window - self._clock()
                if delay > 0:
                    self._sleep(delay)
            self._starts.append(self._clock())


class FeedClient:
    def __init__(self, base_url: str, api_key: str, host_alias: str = "",
                 limiter: RateLimiter | None = None,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        url = httpx.URL(base_url.rstrip("/"))
        # Inside a container "localhost" is the container, not the machine
        # running the feed, so Docker setups supply the host's name.
        if host_alias and url.host in LOOPBACK:
            url = url.copy_with(host=host_alias)
        self._http = httpx.Client(base_url=url, headers={"X-Api-Key": api_key},
                                  transport=transport)
        self._limiter = limiter or RateLimiter()
        self._sleep = sleep

    def __enter__(self) -> "FeedClient":
        return self

    def __exit__(self, *_) -> None:
        self._http.close()

    def companies(self) -> list:
        return self._get("/v1/companies", {}, _check_companies)["companies"]

    def articles(self) -> Iterator:
        """Every raw record on every page, overlaps included."""
        cursor, used = None, set()
        while True:
            params = {} if cursor is None else {"cursor": cursor}
            page = self._get("/v1/news", params, _check_news)
            yield from page["articles"]
            if page["next_cursor"] is None:
                return
            cursor = str(page["next_cursor"])
            if cursor in used:
                raise FeedError(f"feed repeated cursor {cursor!r}")
            used.add(cursor)

    def _get(self, path: str, params: dict, check: Callable[[object], bool]) -> dict:
        """Fetch one page, repeating only this request when it fails."""
        return fetch_json(self._http, self._limiter, self._sleep, path, params, check)


def fetch_json(http: httpx.Client, limiter: RateLimiter, sleep: Callable[[float], None],
               path: str, params: dict, check: Callable[[object], bool],
               timeouts: Sequence[float] | None = None, backoff: float = BACKOFF,
               refusal: Callable[[httpx.Response], str | None] = lambda _: None) -> dict:
    """GET JSON with rate limiting, timeouts, backoff retries and shape checking.

    `refusal` reads an answer that will not get better by asking again."""
    timeouts = timeouts or TIMEOUTS
    for attempt, timeout in enumerate(timeouts):
        try:
            return _get_once(http, limiter, path, params, check, timeout, refusal)
        except _Retry as error:
            log.warning("feed %s %s attempt %d/%d: %s", path, params,
                        attempt + 1, len(timeouts), error)
            reason = error
        if attempt + 1 < len(timeouts):
            sleep(max(reason.wait, backoff * 2 ** attempt))
    raise FeedError(f"{path} failed after {len(timeouts)} attempts: {reason}")


def _get_once(http: httpx.Client, limiter: RateLimiter, path: str, params: dict,
              check: Callable[[object], bool], timeout: float,
              refusal: Callable[[httpx.Response], str | None]) -> dict:
    limiter.wait()  # the only place a request is sent, retries included
    try:
        response = http.get(path, params=params, timeout=timeout)
    except httpx.RequestError as error:  # timeouts, network and protocol errors
        raise _Retry(type(error).__name__) from error
    status = response.status_code
    if status == 429:
        raise _Retry("rate limited", _retry_after(response))
    if status == 408 or status >= 500:
        raise _Retry(f"HTTP {status}", _retry_after(response))
    if status != 200:  # a wrong key or path will not fix itself
        raise FeedError(f"{path} returned HTTP {status}")
    reason = refusal(response)
    if reason:
        raise FeedError(f"{path} refused the request: {reason}")
    try:
        body = response.json()
    except ValueError as error:
        raise _Retry("malformed JSON") from error
    if not check(body):
        raise _Retry("unexpected response shape")
    return body


def _check_companies(body: object) -> bool:
    return isinstance(body, dict) and isinstance(body.get("companies"), list)


def _check_news(body: object) -> bool:
    """A missing next_cursor is a broken page: treating it as the end loses data."""
    return (isinstance(body, dict) and isinstance(body.get("articles"), list)
            and "next_cursor" in body
            and isinstance(body["next_cursor"], (str, int, type(None))))


def _retry_after(response: httpx.Response) -> float:
    """Retry-After is either a number of seconds or an HTTP date."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isdecimal():
        seconds = float(value)
    else:
        try:
            when = parsedate_to_datetime(value)
            seconds = (when - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError):
            return 0
    return min(max(seconds, 0), MAX_RETRY_AFTER)
