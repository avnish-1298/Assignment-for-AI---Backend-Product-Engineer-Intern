"""Score the service on companies it has never seen: python evals/run_generalisation.py [--blind | --holdout]

Three independent sets live in evals/generalisation/: article cases, a second feed, and
conversations about that feed's companies. The expected answers were written before the
first run. A failure is always printed and counted.
--json FILE also saves the results. --blind scores evals/blind/ instead, a set written
after the first one had been used to improve the rules. --holdout scores evals/holdout/,
which was written after the rules were frozen and must not be used to change them.
"""
import json
import logging
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import db, ingest  # noqa: E402
from app.main import create_app  # noqa: E402

FOLDER = Path(__file__).parent / "generalisation"
BLIND = Path(__file__).parent / "blind"
HOLDOUT = Path(__file__).parent / "holdout"
CASES = json.loads((FOLDER / "article_cases.json").read_text())
FEED = json.loads((FOLDER / "second_feed.json").read_text())
FEED_EXPECTED = json.loads((FOLDER / "second_feed_expected.json").read_text())
CHATS = json.loads((FOLDER / "chat_cases.json").read_text())["conversations"]
CHAT_FIELDS = {"intent", "tickers", "reply", "article_ids", "needs_confirmation"}
NAMES = {"company": "Article company identification", "event_type": "Event type",
         "status": "Event status", "value": "Value extraction", "sentiment": "Sentiment",
         "verbatim": "Quotes found verbatim in the body",
         "evidence": "Quote contains the expected evidence", "intent": "Chat intent",
         "chat_company": "Chat company resolution", "deletion": "Deletion workflows"}


class ListFeed:
    def __init__(self, companies, articles):
        self._companies, self._articles = companies, articles

    def companies(self):
        return self._companies

    def articles(self):
        return iter(self._articles)


class Score:
    """Counts right answers per metric and explains the wrong ones."""
    def __init__(self):
        self.right, self.total = Counter(), Counter()  # one count per checked answer
        self.failures: list[dict] = []

    def mark(self, metric, want, got, right=None) -> bool:
        right = want == got if right is None else right
        self.total[metric] += 1
        self.right[metric] += right
        if not right:
            self.failures.append({"metric": metric, "expected": want, "actual": got})
        return right

    def add(self, other: "Score") -> None:
        self.right += other.right
        self.total += other.total


@contextmanager
def service(companies, articles):
    """The real application with its own database, loaded through the real pipeline."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "eval.db"
        with TestClient(create_app(path)) as client:
            def load():
                return ingest.run(path, ListFeed(companies, articles))
            load()
            yield client, path, load


def score_articles(client, path, companies, expect) -> Score:
    """Compare what the API says about every company with `expect`."""
    score = Score()
    with db.connect(path) as connection:
        bodies = dict(connection.execute(
            "SELECT id, body_text FROM articles WHERE status = 'published'").fetchall())
    events, moods = {}, {}
    for ticker in (company["ticker"] for company in companies):
        events[ticker] = client.get(f"/companies/{ticker}/timeline").json()["events"]
        moods[ticker] = {m["article_id"]: m for m in client.get(
            f"/companies/{ticker}/sentiment").json()["articles"]}
    for article_id in bodies:
        score.mark("company", sorted(t for t, w in expect.items() if article_id in w["articles"]),
                   sorted(t for t, found in moods.items() if article_id in found))
    for ticker, found in moods.items():
        wanted = expect.get(ticker, {"events": [], "articles": {}})
        for want in wanted["events"]:
            # The event an article belongs to; a wrongly split or merged event fails below.
            # An article may report two events, so one of the wanted type is preferred.
            got = next(iter(sorted((e for e in events[ticker] if set(e["article_ids"]) & set(want["article_ids"])),
                                   key=lambda e: e["event_type"] != want["event_type"])), {})
            for field in ("event_type", "status", "value"):
                score.mark(field, want[field], got.get(field, "no event"))
        got_groups = sorted(sorted(e["article_ids"]) for e in events[ticker])
        want_groups = sorted(sorted(e["article_ids"]) for e in wanted["events"])
        if got_groups != want_groups:
            score.failures.append({"metric": "events", "expected": want_groups, "actual": got_groups})
        for article_id, want in wanted["articles"].items():
            got = found.get(article_id, {"sentiment": "no mention", "quote": ""})
            score.mark("sentiment", want["sentiment"], got["sentiment"])
            score.mark("evidence", want["evidence"], got["quote"], want["evidence"] in got["quote"])
        for article_id, got in found.items():
            score.mark("verbatim", "a quote from the body", got["quote"],
                       bool(got["quote"]) and got["quote"] in bodies[article_id])
    return score


def run_case(case, companies=CASES["companies"]) -> Score:
    with service(companies, case["articles"]) as (client, path, _):
        return score_articles(client, path, companies, case["expect"])


def run_second_feed() -> Score:
    with service(FEED["companies"], FEED["articles"]) as (client, path, _):
        return score_articles(client, path, FEED["companies"], FEED_EXPECTED["expect"])


def run_chat(conversation, feed=FEED) -> Score:
    score = Score()
    with service(feed["companies"], feed["articles"]) as (client, _, load):
        for step in conversation["steps"]:
            before = len(score.failures)
            if "ingest" in step:
                load()
            elif "reset" in step:
                client.post("/reset")
            elif "check" in step:
                _check_stored(client, step, score)
            else:
                _check_reply(client, step, score)
            for failure in score.failures[before:]:
                failure["input"] = step.get("message", f"stored data of {step.get('check')}")
    if conversation["group"] in ("deletion", "cancellation"):
        score.total["deletion"] += 1
        score.right["deletion"] += not score.failures
    return score


def _check_stored(client, step, score) -> None:
    events = client.get(f"/companies/{step['check']}/timeline").json()["events"]
    moods = client.get(f"/companies/{step['check']}/sentiment").json()["articles"]
    for name, got in (("timeline", [i for e in events for i in e["article_ids"]]),
                      ("sentiment list", [m["article_id"] for m in moods])):
        if sorted(got) != sorted(step["article_ids"]):
            score.failures.append({"metric": name, "expected": sorted(step["article_ids"]),
                                   "actual": sorted(got)})


def _check_reply(client, step, score) -> None:
    got = client.post("/chat", json={"session_id": step["session"],
                                     "message": step["message"]}).json()
    score.mark("intent", step["intent"], got.get("intent"))
    score.mark("chat_company", sorted(step["tickers"]), sorted(got.get("tickers", [])))
    checks = [("response fields", sorted(CHAT_FIELDS), sorted(got)),
              ("needs_confirmation", step["confirm"], got.get("needs_confirmation"))]
    if "article_ids" in step:
        checks.append(("article_ids", sorted(step["article_ids"]), sorted(got["article_ids"])))
    for text in step.get("reply_has", []):
        checks.append(("reply text", text, text if text in got["reply"] else got["reply"]))
    for metric, want, answer in checks:
        if want != answer:
            score.failures.append({"metric": metric, "expected": want, "actual": answer})


def main(folder: Path = FOLDER) -> dict:
    total, results = Score(), []
    cases = json.loads((folder / "article_cases.json").read_text())
    chats = json.loads((folder / "chat_cases.json").read_text())["conversations"]
    # The blind conversations are about the second feed too; the holdout has its own.
    feed = json.loads((folder / "feed.json").read_text()) if (folder / "feed.json").exists() else FEED
    runs = [(c["id"], c["topic"], " | ".join(a["body"] for a in c["articles"]),
             lambda c=c: run_case(c, cases["companies"])) for c in cases["cases"]]
    if folder == FOLDER:
        runs.append(("SECOND-FEED", "whole feed", "second_feed.json", run_second_feed))
    runs += [(c["id"], c["group"], " > ".join(s["message"] for s in c["steps"] if "message" in s),
              lambda c=c: run_chat(c, feed)) for c in chats]
    for test_id, topic, text, run in runs:
        score = run()
        total.add(score)
        results.append({"id": test_id, "topic": topic, "input": text, "failures": score.failures,
                        "counts": {NAMES[k]: [score.right[k], n] for k, n in score.total.items()}})
        print("FAIL" if score.failures else "PASS", test_id, topic)
    failed = [r for r in results if r["failures"]]
    print(f"\n{len(failed)} failed")
    for result in failed:
        print(f"\n{result['id']} ({result['topic']})\n  input:    {result['input']}")
        for failure in result["failures"]:
            if failure.get("input", result["input"]) != result["input"]:
                print(f"  at:       {failure['input']}")
            print(f"  wrong:     {NAMES.get(failure['metric'], failure['metric']).lower()}\n"
                  f"  expected: {failure['expected']}\n  actual:   {failure['actual']}")
    print()
    metrics = {name: {"right": total.right[key], "total": total.total[key]}
               for key, name in NAMES.items()}
    metrics["Overall (cases passed)"] = {"right": len(results) - len(failed), "total": len(results)}
    for name, value in metrics.items():
        print(f"{name:40}{value['right']:4} of {value['total']:<4}"
              f"{100 * value['right'] / value['total']:6.1f}%")
    return {"metrics": metrics, "results": results}


if __name__ == "__main__":
    logging.disable(logging.WARNING)  # rejected records are expected here
    report = main(BLIND if "--blind" in sys.argv else HOLDOUT if "--holdout" in sys.argv else FOLDER)
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps(report, indent=1, ensure_ascii=False))
    sys.exit(any(result["failures"] for result in report["results"]))
