# Setup

Status: **Phase 1 (skeleton)**. `/reset`, timeline and sentiment read real storage.
`/ingest` and `/chat` are stubs that return valid shapes but do no work yet.

## Run

```bash
docker compose up --build          # service on http://localhost:8000
```

In other terminals:

```bash
python3 feed/server.py             # the supplied feed, port 9000
python3 samples/check.py           # the supplied smoke check
```

Without Docker (Python 3.10 or newer):

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
```

No LLM key is needed. `DB_PATH` changes the database file (default `data/news.db`).

## Test

```bash
.venv/bin/python -m pytest
```

## Architecture

- `app/main.py`: HTTP endpoints only
- `app/schemas.py`: request and response shapes from the contract
- `app/db.py`: SQLite schema, transactions and reads
- `app/config.py`: environment settings

Articles and mentions are the source of truth; events are derived and can be rebuilt.
Deletions are stored per article **and** company, so deleting one company leaves a shared
article in place for the others. They last until `/reset`.

`API_CONTRACT.md` does not say what an unknown ticker returns. The service uses the only
documented shape, with an empty list.
