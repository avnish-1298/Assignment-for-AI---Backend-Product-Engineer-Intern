# Market News Assistant

A backend that reads company news from an unreliable feed, turns it into events and sentiment
with evidence, and answers questions about it in chat. It uses rules only: no LLM, no external
AI service and no AI key.

- [SETUP.md](SETUP.md): install, run, configure and test
- [NOTES.md](NOTES.md): decisions, limits, measured results, scaling and security
- [evals/REPORT.md](evals/REPORT.md): every evaluation metric and failure
- [API_CONTRACT.md](API_CONTRACT.md): the required request and response shapes
- [ASSIGNMENT.md](ASSIGNMENT.md): the original brief

## Run it

With Docker running:

```bash
docker compose up --build
```

The service is then on http://localhost:8000. To load the supplied news, in other terminals:

```bash
python3 feed/server.py        # the supplied feed, port 9000
python3 samples/check.py      # loads it and asks a few questions
```

## Test it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Features

- **Ingestion**: follows every page, keeps to the feed's rate limit, retries errors, stalls and
  broken JSON, and stores all of a feed or none of it.
- **Articles**: the highest valid version wins; withdrawals, corrections and denials are applied.
- **Understanding**: companies with similar names, eight event types, main figure, status, tone
  per company, and a quote copied exactly from the article. English and some Hinglish.
- **Events**: several reports of one real event become one event.
- **Chat**: all eight intents, typing errors, follow-ups per session, a question when a request is
  unclear, and refusal of investment advice and attempts to change its rules.
- **Deletion**: shows what will go, deletes only after a plain "yes", and stays deleted when the
  feed is read again, until `/reset`.

New wording is the main weakness: the last unseen evaluation set scored 39 of 79. See [NOTES.md](NOTES.md).

## API

| Method and path | Purpose |
|---|---|
| `POST /reset` | Delete all stored data and chat sessions |
| `POST /ingest` | Read a feed: `{"feed_url": "http://localhost:9000"}` |
| `GET /companies/{ticker}/timeline` | Events of one company |
| `GET /companies/{ticker}/sentiment` | Tone and quote per article |
| `POST /chat` | Ask or delete: `{"session_id": "s1", "message": "what happened to ABC?"}` |

Interactive documentation is at http://localhost:8000/docs.

## Technology

Python, FastAPI and Uvicorn, SQLite, httpx for the feed, pytest, Docker Compose.

## Architecture

```
feed -> feed.py -> articles.py -> ingest.py -> SQLite (articles)
                                                  |
                        intelligence/ (rules) -> mentions -> events
                                                  |
              timeline, sentiment  <- db.py <-----+-----> chat/ (rules, sessions)
```

| Path | Role |
|---|---|
| `app/main.py`, `app/schemas.py` | HTTP endpoints and contract shapes |
| `app/feed.py` | Authentication, pagination, rate limit, timeouts, retries |
| `app/articles.py`, `app/ingest.py` | Validate and clean records, choose versions, store |
| `app/intelligence/` | Companies, events, figures, tone, quotes, merging |
| `app/chat/` | Understand a message, keep the session, word the answer |
| `app/db.py`, `app/config.py` | Schema, transactions and queries; environment settings |
| `tests/`, `evals/` | pytest suite; evaluation cases, scripts and report |

Articles are the source of truth. Mentions (what one article says about one company) and events
are derived from them again after every ingest, in one transaction.
