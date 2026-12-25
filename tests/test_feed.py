"""Feed client behaviour against scripted responses; no network and no real waiting."""
import httpx
import pytest

from app import feed
from app.feed import FeedClient, FeedError, RateLimiter

LAST = {"articles": [], "next_cursor": None}


def ok(*ids, following=None):
    return httpx.Response(200, json={"articles": [{"id": i} for i in ids],
                                     "next_cursor": following})


class Script:
    """Answers requests from a list; an exception in the list is raised."""

    def __init__(self, *steps):
        self.steps, self.requests, self.waits = list(steps), [], []

    def __call__(self, request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def client(self, url="http://feed.test", **options):
        # Pacing has its own tests in test_rate_limit.py; here it must not wait.
        options.setdefault("limiter", RateLimiter(limit=1000))
        return FeedClient(url, "test-key", transport=httpx.MockTransport(self),
                          sleep=self.waits.append, **options)

    def read(self):
        return [record["id"] for record in self.client().articles()]

    @property
    def cursors(self):
        return [r.url.params.get("cursor") for r in self.requests]


def test_follows_cursors_to_the_end_and_sends_the_key():
    script = Script(ok("a", following="p2"), ok("b", following="p3"), ok("c"))
    assert script.read() == ["a", "b", "c"]
    assert script.cursors == [None, "p2", "p3"]
    assert {r.headers["X-Api-Key"] for r in script.requests} == {"test-key"}
    assert script.waits == []


@pytest.mark.parametrize("failure", [
    httpx.Response(500),
    httpx.Response(503),
    httpx.ReadTimeout("slow"),
    httpx.ConnectError("refused"),
    httpx.RemoteProtocolError("cut off"),
    httpx.Response(200, text='{"articles": [{"id": "n0'),
    httpx.Response(200, json=[]),
    httpx.Response(200, json={"articles": None, "next_cursor": None}),
    httpx.Response(200, json={"articles": []}),  # no next_cursor: not a last page
], ids=["500", "503", "timeout", "connect", "protocol", "truncated", "list",
        "null-articles", "no-cursor"])
def test_temporary_failure_repeats_the_same_cursor(failure):
    script = Script(ok("a", following="p2"), failure, ok("b"))
    assert script.read() == ["a", "b"]
    assert script.cursors == [None, "p2", "p2"]


def test_backoff_doubles_and_timeouts_grow():
    script = Script(*[httpx.Response(500)] * 3, httpx.Response(200, json=LAST))
    script.read()
    assert script.waits == [0.5, 1, 2]
    assert [r.extensions["timeout"]["read"] for r in script.requests] == [5, 10, 15, 15]


@pytest.mark.parametrize("header, wait", [
    ("3", 3), ("0", 0.5), ("9999", feed.MAX_RETRY_AFTER), ("soon", 0.5),
    ("Fri, 01 Jan 2100 00:00:00 GMT", feed.MAX_RETRY_AFTER),
    ("Sat, 01 Jan 2000 00:00:00 GMT", 0.5)])
def test_rate_limit_waits_as_asked(header, wait):
    script = Script(httpx.Response(429, headers={"Retry-After": header}), ok("a"))
    assert script.read() == ["a"]
    assert script.waits == [wait]


def test_gives_up_after_a_fixed_number_of_attempts():
    script = Script(*[httpx.Response(500)] * 50)
    with pytest.raises(FeedError):
        script.read()
    assert len(script.requests) == len(feed.TIMEOUTS)
    assert len(script.waits) == len(feed.TIMEOUTS) - 1  # no wait after the last


@pytest.mark.parametrize("status", [302, 400, 401, 404])
def test_permanent_error_is_not_retried(status):
    script = Script(httpx.Response(status))
    with pytest.raises(FeedError, match=str(status)):
        script.read()
    assert len(script.requests) == 1


def test_repeated_cursor_does_not_loop_forever():
    with pytest.raises(FeedError, match="repeated"):
        Script(ok("a", following="p2"), ok("b", following="p2")).read()


@pytest.mark.parametrize("url, alias, host", [
    ("http://localhost:9000/", "host.docker.internal", "host.docker.internal"),
    ("http://127.0.0.1:9000", "host.docker.internal", "host.docker.internal"),
    ("http://localhost:9000", "", "localhost"),
    ("http://news.test:9000", "host.docker.internal", "news.test")])
def test_only_loopback_hosts_use_the_docker_alias(url, alias, host):
    script = Script(ok())
    list(script.client(url, host_alias=alias).articles())
    sent = script.requests[0].url
    assert (sent.host, sent.port, sent.path) == (host, 9000, "/v1/news")
