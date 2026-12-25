"""Score the chat cases through the HTTP API: python evals/run_chat.py

Every conversation gets its own database. Companies and articles are invented.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import ingest  # noqa: E402
from app.main import create_app  # noqa: E402

DATA = json.loads((Path(__file__).parent / "chat_cases.json").read_text())
FIELDS = {"intent", "tickers", "reply", "article_ids", "needs_confirmation"}


class ChatFeed:
    def companies(self):
        return DATA["companies"]

    def articles(self):
        return iter(DATA["articles"])


def check(conversation: dict) -> list[str]:
    """Everything that differs from what the conversation expects."""
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "chat.db"
        with TestClient(create_app(path)) as client:
            ingest.run(path, ChatFeed())
            for step in conversation["steps"]:
                if "ingest" in step:
                    ingest.run(path, ChatFeed())
                elif "reset" in step:
                    client.post("/reset")
                elif "check" in step:
                    problems += _check_company(client, step)
                else:
                    problems += _check_reply(client, step)
    return problems


def _check_company(client: TestClient, step: dict) -> list[str]:
    ticker, want = step["check"], sorted(step["article_ids"])
    events = client.get(f"/companies/{ticker}/timeline").json()["events"]
    moods = client.get(f"/companies/{ticker}/sentiment").json()["articles"]
    got = (sorted(i for e in events for i in e["article_ids"]),
           sorted(m["article_id"] for m in moods))
    return [] if got == (want, want) else [f"{ticker} has {got}, want {want}"]


def _check_reply(client: TestClient, step: dict) -> list[str]:
    response = client.post("/chat", json={"session_id": step["session"],
                                          "message": step["message"]})
    if response.status_code != 200:
        return [f"{step['message']!r}: HTTP {response.status_code}"]
    got = response.json()
    problems = [] if set(got) == FIELDS and got["reply"] else ["response shape is wrong"]
    for name, value, want in (
            ("intent", got["intent"], step["intent"]),
            ("tickers", sorted(got["tickers"]), sorted(step["tickers"])),
            ("needs_confirmation", got["needs_confirmation"], step["confirm"]),
            ("article_ids", sorted(got["article_ids"]),
             sorted(step.get("article_ids", got["article_ids"])))):
        if value != want:
            problems.append(f"{step['message']!r} {name}: got {value}, want {want}")
    problems += [f"{step['message']!r}: reply lacks {text!r}: {got['reply']!r}"
                 for text in step.get("reply_has", []) if text not in got["reply"]]
    problems += [f"{step['message']!r}: reply contains {text!r}"
                 for text in step.get("reply_lacks", []) if text in got["reply"]]
    return problems


if __name__ == "__main__":
    passed = 0
    for conversation in DATA["conversations"]:
        found = check(conversation)
        passed += not found
        print("FAIL" if found else "PASS", conversation["name"])
        if found and "known_gap" in conversation:
            print("      known gap:", conversation["known_gap"])
        for problem in found:
            print("     ", problem)
    print(f"\n{passed} of {len(DATA['conversations'])} conversations pass")
