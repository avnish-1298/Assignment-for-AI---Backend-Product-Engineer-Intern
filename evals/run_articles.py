"""Score the article cases: python evals/run_articles.py

Each case is ingested into its own temporary database, so this exercises the same
code as the service. Companies and articles are invented; none come from feed/.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app import db, ingest  # noqa: E402

DATA = json.loads((Path(__file__).parent / "article_cases.json").read_text())


class CaseFeed:
    def __init__(self, records):
        self.records = records

    def companies(self):
        return DATA["companies"]

    def articles(self):
        return iter(self.records)


def check(case: dict) -> list[str]:
    """Everything that differs from what the case expects; empty means a pass."""
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "case.db"
        db.init(path)
        ingest.run(path, CaseFeed(case["articles"]))
        with db.connect(path) as connection:
            bodies = dict(connection.execute("SELECT id, body_text FROM articles").fetchall())
            for ticker in (company["ticker"] for company in DATA["companies"]):
                want = case["expect"].get(ticker, {"events": [], "sentiment": {}})
                events = [{k: v for k, v in event.items() if k != "date"}
                          for event in db.timeline(connection, ticker)]
                moods = db.sentiment(connection, ticker)
                if events != want["events"]:
                    problems.append(f"{ticker} events: got {events}, want {want['events']}")
                got = {m["article_id"]: m["sentiment"] for m in moods}
                if got != want["sentiment"]:
                    problems.append(f"{ticker} sentiment: got {got}, want {want['sentiment']}")
                problems += [f"{ticker} quote is not in {m['article_id']}: {m['quote']!r}"
                             for m in moods
                             if not m["quote"] or m["quote"] not in bodies[m["article_id"]]]
    return problems


if __name__ == "__main__":
    passed = 0
    for case in DATA["cases"]:
        problems = check(case)
        passed += not problems
        print("PASS" if not problems else "FAIL", case["name"])
        if problems and "known_gap" in case:
            print("      known gap:", case["known_gap"])
        for problem in problems:
            print("     ", problem)
    print(f"\n{passed} of {len(DATA['cases'])} cases pass")
