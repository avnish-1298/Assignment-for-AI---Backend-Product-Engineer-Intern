# Market News Assistant

A backend that reads company news from an unreliable feed, turns it into events and sentiment with
evidence, and answers questions about it in chat. No API key is needed: it uses rules, plus a small
classifier that runs inside the service.

**Built with** Python, FastAPI, SQLite, httpx, pytest and Docker.

## Run it

You need [Docker](https://docs.docker.com/get-docker/) running, Python 3.11 or newer, and ports 8000 and 9000 free.
Open three terminals in this folder.

**Terminal 1: the service**

```bash
docker compose up --build
```

Wait for `Uvicorn running on http://0.0.0.0:8000`.

**Terminal 2: the supplied news feed**

```bash
python3 feed/server.py
```

**Terminal 3: load the news and ask some questions**

```bash
python3 samples/check.py
```

This clears stored data, loads the feed in about ten seconds and prints the answers. The first line should be
`ingest {'stored': 22, 'rejected': ['n011', 'n017', 'n023']}`.

Now ask your own question, or use the interactive page at http://localhost:8000/docs:

```bash
curl -X POST localhost:8000/chat -H 'Content-Type: application/json' \
     -d '{"session_id": "s1", "message": "What happened to Kovrin?"}'
```

Stop with Ctrl+C. [SETUP.md](SETUP.md) covers running without Docker, settings, live GDELT news and troubleshooting.

## Test it

Neither Docker nor a running service is needed.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                  # 1,320 pass, 1 known gap (sarcasm)
.venv/bin/python evals/run_unseen.py        # accuracy, round 3 below
```

## Accuracy

Measured on 150 cases written after the code they test was frozen. These are first-run scores:

| | Unusual wording (round 2) | Ordinary wording (round 3) | Together |
|---|---|---|---|
| Event type | 22 of 30 | 43 of 45 | **87%** |
| Sentiment | 22 of 30 | 42 of 45 | **85%** |
| Main figure | 28 of 30 | 44 of 45 | **96%** |
| Article fully correct (all three) | 18 of 30 | 42 of 45 | **80%** |
| Chat intent | 23 of 30 | 44 of 45 | **89%** |

- **Unusual wording is the weak spot:** 60% of those articles were fully correct. The rules alone got 40%.
- The older sets in `evals/` score 98 to 100%, but the code was improved on them. They only show that nothing broke.
- The cases have the same author as the code, so cases by someone else may score differently.

Method and every failure: [evals/REPORT.md](evals/REPORT.md).

## What it does

- **Reads the feed safely:** pages, rate limits, errors, stalls, broken JSON, new versions and withdrawals.
- **Understands articles:** company, event type, status, main figure, and sentiment with an exact quote.
- **Merges reports:** several articles about one event become one event; corrections and denials are applied.
- **Chats:** handles typos, Hinglish and follow-ups, asks when unsure, and refuses investment advice.
- **Deletes carefully:** only after a clear "yes", and the news stays deleted when the feed is read again.

| Endpoint | Purpose |
|---|---|
| `POST /ingest` | Read a feed: `{"feed_url": "http://localhost:9000"}` |
| `GET /companies/{ticker}/timeline` | Events of one company |
| `GET /companies/{ticker}/sentiment` | Sentiment and quote per article |
| `POST /chat` | Ask or delete: `{"session_id": "s1", "message": "..."}` |
| `POST /reset` | Delete all data and chat sessions |
| `POST /ingest/gdelt` | Bonus: live headlines from GDELT, no key needed |

## How it works

```
feed -> validate, pick versions -> SQLite -> rules, then classifier -> events and sentiment -> API and chat
```

| Path | Role |
|---|---|
| `app/feed.py`, `app/gdelt.py` | Read the supplied feed and GDELT |
| `app/articles.py`, `app/ingest.py`, `app/db.py` | Validate and store |
| `app/intelligence/` | Companies, events, figures, sentiment, merging, classifier |
| `app/chat/` | Understand messages, keep sessions, word answers |
| `tests/`, `evals/` | Tests; evaluation cases, scripts and report |

Design decisions, limits, cost and scaling: [NOTES.md](NOTES.md). The brief: [ASSIGNMENT.md](ASSIGNMENT.md).
