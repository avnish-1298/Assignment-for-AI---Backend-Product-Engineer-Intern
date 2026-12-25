# Setup

Status: **Phase 2 (ingestion)**. `/ingest` reads the feed and stores companies and articles.
Events and sentiment are not extracted yet, so timeline and sentiment are empty, and
`/chat` is a stub that always asks for clarification.

## Run

```bash
docker compose up --build          # service on http://localhost:8000
```

In other terminals:

```bash
python3 feed/server.py             # the supplied feed, port 9000
python3 samples/check.py           # the supplied smoke check
```

Without Docker (Python 3.11 or newer):

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
FEED_API_KEY=demo-key .venv/bin/uvicorn app.main:app --port 8000
```

No LLM key is needed. Settings, all optional at startup:

| Variable | Meaning |
|---|---|
| `DB_PATH` | Database file, default `data/news.db` |
| `FEED_API_KEY` | Sent to the feed as `X-Api-Key`. Docker Compose sets the public demo value; without it the supplied feed answers 401 |
| `FEED_HOST_ALIAS` | Replaces `localhost` in `feed_url`. Docker Compose sets it so the container can reach a feed on the host |

## Test

```bash
.venv/bin/python -m pytest
```

## Architecture

- `app/main.py`: HTTP endpoints only
- `app/schemas.py`: request and response shapes from the contract
- `app/feed.py`: feed client (authentication, pagination, rate limit, timeouts, retries)
- `app/articles.py`: record validation and HTML cleaning
- `app/ingest.py`: one ingestion run, including choosing between versions
- `app/db.py`: SQLite schema, transactions, reads and writes
- `app/config.py`: environment settings

Articles and mentions are the source of truth; events are derived and can be rebuilt.
Deletions are stored per article **and** company, so deleting one company leaves a shared
article in place for the others. They last until `/reset`. Every read applies the same
visibility rule (`VISIBLE` in `app/db.py`), so all endpoints agree on what is hidden.

The feed allows 4 requests in 2 seconds, and all ingests in the process share one limiter
that keeps to it. Running several worker processes would need a limiter shared between them.

The feed is read completely before anything is stored, in one transaction. If a page still
fails after six attempts, `/ingest` returns 502 and the stored data is unchanged. `stored`
counts the distinct valid articles in the feed, withdrawn ones included. An invalid newer
version is reported in `rejected`, and the valid older version is kept.

`API_CONTRACT.md` does not say what an unknown ticker returns. The service uses the only
documented shape, with an empty list.
