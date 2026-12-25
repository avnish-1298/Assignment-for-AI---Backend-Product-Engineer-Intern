"""Request pacing on a fake clock: exact times, no real waiting."""
import threading

import httpx
import pytest

from app import feed
from app.feed import RATE_LIMIT, RATE_WINDOW, FeedClient, RateLimiter

FEED_WINDOW = 2.0  # what the feed enforces


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TimedFeed:
    """A feed of `pages` pages. `failures` maps a request number to its response."""

    def __init__(self, clock, pages=1, failures=None, latency=0.0):
        self.clock, self.pages = clock, pages
        self.failures, self.latency = failures or {}, latency
        self.times, self.cursors = [], []

    def __call__(self, request):
        self.times.append(self.clock.now)
        self.cursors.append(request.url.params.get("cursor"))
        self.clock.now += self.latency
        failure = self.failures.get(len(self.times))
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return failure
        if request.url.path == "/v1/companies":
            return httpx.Response(200, json={"companies": []})
        following = int(self.cursors[-1] or 0) + 1
        return httpx.Response(200, json={
            "articles": [], "next_cursor": str(following) if following < self.pages else None})

    def client(self, limiter):
        return FeedClient("http://feed.test", "k", limiter=limiter, sleep=self.clock.sleep,
                          transport=httpx.MockTransport(self))


def busiest(times, window=FEED_WINDOW):
    """The most requests started in any rolling window, both ends included."""
    return max(sum(start <= t <= start + window for t in times) for start in times)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(clock):
    return RateLimiter(clock=clock, sleep=clock.sleep)


def test_configured_limit_is_inside_the_feeds_limit():
    assert RATE_LIMIT <= 4 and RATE_WINDOW > FEED_WINDOW


def test_burst_is_allowed_then_requests_wait_for_the_window(clock, limiter):
    times = []
    for _ in range(9):
        limiter.wait()
        times.append(clock.now)
    assert times == pytest.approx([0] * 4 + [RATE_WINDOW] * 4 + [2 * RATE_WINDOW])


def test_window_rolls_instead_of_restarting(clock, limiter):
    times = []
    for gap in (0, 1.5, 0, 0, 0, 0, 0, 0):
        clock.now += gap
        limiter.wait()
        times.append(clock.now)
    assert busiest(times) == 4
    # One slot frees at 2.1; the other three were taken at 1.5 and free at 3.6.
    assert times == pytest.approx([0, 1.5, 1.5, 1.5, 2.1, 3.6, 3.6, 3.6])


def test_no_wait_when_requests_are_already_slow(clock, limiter):
    source = TimedFeed(clock, pages=6, latency=1)
    list(source.client(limiter).articles())
    assert source.times == [0, 1, 2, 3, 4, 5]


@pytest.mark.parametrize("latency", [0, 0.05, 0.6])
def test_company_lookup_pages_and_retries_share_the_limit(clock, limiter, latency):
    failures = {3: httpx.Response(500), 6: httpx.ReadTimeout("slow"),
                8: httpx.Response(200, text='{"art'),
                11: httpx.Response(429, headers={"Retry-After": "1"})}
    source = TimedFeed(clock, pages=10, failures=failures, latency=latency)
    client = source.client(limiter)
    client.companies()
    list(client.articles())
    assert len(source.times) == 1 + 10 + len(failures)
    assert busiest(source.times) <= 4
    # Each failed request is followed by the same cursor.
    assert all(source.cursors[n - 1] == source.cursors[n] for n in failures)


def test_separate_clients_share_one_limiter(clock, limiter):
    source = TimedFeed(clock, pages=3)
    for _ in range(3):
        with source.client(limiter) as client:
            client.companies()
            list(client.articles())
    assert len(source.times) == 12
    assert busiest(source.times) == 4


@pytest.mark.parametrize("asked", [1, 7])
def test_retry_after_is_still_respected(clock, limiter, asked):
    refusal = httpx.Response(429, headers={"Retry-After": str(asked)})
    source = TimedFeed(clock, failures={1: refusal})
    list(source.client(limiter).articles())
    assert source.times == [0, asked]


def test_retries_stay_bounded_with_backoff(clock, limiter):
    source = TimedFeed(clock, failures={n: httpx.Response(500) for n in range(1, 50)})
    with pytest.raises(feed.FeedError):
        list(source.client(limiter).articles())
    # Backoff alone gives 0, 0.5, 1.5, 3.5, 7.5, 15.5, which is already slow enough.
    assert source.times == [0, 0.5, 1.5, 3.5, 7.5, 15.5]


def test_threads_cannot_exceed_the_limit_together(clock, limiter):
    threads = [threading.Thread(target=lambda: [limiter.wait() for _ in range(4)])
               for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # 20 requests, 4 at a time, need exactly four waits however they interleave.
    assert clock.now == pytest.approx(4 * RATE_WINDOW)
