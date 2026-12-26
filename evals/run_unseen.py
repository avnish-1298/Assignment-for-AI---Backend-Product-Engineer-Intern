"""Score sentences and messages written after the rules were frozen: python evals/run_unseen.py [--round N] [--app FOLDER]

Round 3 is the newest. Rounds 1 and 2 were later used to improve the code, so they are no longer unseen.

--app scores another version of the code, for example an older commit unpacked with
`git archive <commit> app | tar -x -C FOLDER`, so that two versions meet the same cases.
"""
import json
import logging
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, sys.argv[sys.argv.index("--app") + 1] if "--app" in sys.argv else str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import ingest  # noqa: E402
from app.main import create_app  # noqa: E402

ROUND = sys.argv[sys.argv.index("--round") + 1] if "--round" in sys.argv else "3"
UNSEEN = ROOT / "evals" / "unseen" / f"round{ROUND}"
FEED = json.loads((ROOT / "evals" / "holdout" / "feed.json").read_text())
COMPANY = {"ticker": "ZORB", "name": "Zorbex Motors", "aliases": ["Zorbex"]}
TONES = {"0": "neutral", "+": "positive", "-": "negative", "m": "mixed"}


class ListFeed:
    def __init__(self, companies, articles):
        self._companies, self._articles = companies, articles

    def companies(self):
        return self._companies

    def articles(self):
        return iter(self._articles)


def lines(name: str) -> list[str]:
    return [x for x in (UNSEEN / name).read_text().splitlines() if x.strip() and not x.startswith("#")]


def score_articles(name: str) -> None:
    cases = [line.split("|", 3) for line in lines(name)]
    articles = [{"id": f"u{n}", "version": 1, "status": "published", "headline": "News", "body": case[3],
                 "source": "Wire", "published_at": f"{1900 + n}-01-01T00:00:00+00:00"}  # years apart: never merged
                for n, case in enumerate(cases)]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "unseen.db"
        with TestClient(create_app(path)) as client:
            ingest.run(path, ListFeed([COMPANY], articles))
            events = {e["article_ids"][0]: e for e in client.get("/companies/ZORB/timeline").json()["events"]}
            moods = {m["article_id"]: m["sentiment"]
                     for m in client.get("/companies/ZORB/sentiment").json()["articles"]}
    right = {"event type": 0, "tone": 0, "main figure": 0, "all three": 0}
    for n, (kind, tone, value, body) in enumerate(cases):
        event = events.get(f"u{n}", {"event_type": "missing", "value": None})
        checks = {"event type": event["event_type"] == kind, "tone": moods.get(f"u{n}") == TONES[tone],
                  "main figure": (event["value"] or 0) == float(value)}
        checks["all three"] = all(checks.values())
        for check, passed in checks.items():
            right[check] += passed
        if not checks["all three"]:
            print(f"FAIL want {kind}, {TONES[tone]}, {value}; got {event['event_type']}, "
                  f"{moods.get(f'u{n}')}, {event['value']}: {body}")
    print(f"\n{name}: " + ", ".join(f"{check} {count} of {len(cases)}" for check, count in right.items()) + "\n")


def score_chat() -> None:
    cases, right = lines("chat.txt"), 0
    for line in cases:
        want, messages = line.split("|", 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "unseen.db"
            with TestClient(create_app(path)) as client:
                ingest.run(path, ListFeed(FEED["companies"], FEED["articles"]))
                for message in messages.split(">"):
                    got = client.post("/chat", json={"session_id": "s", "message": message.strip()}).json()
        right += got["intent"] == want
        if got["intent"] != want:
            print(f"FAIL want {want}, got {got['intent']}: {messages}")
    print(f"\nchat.txt: intent {right} of {len(cases)}")


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    score_articles("articles.txt")
    score_chat()
