# Setup

For macOS and Linux. Run every command from the repository's folder.

## Prerequisites

- **To run it:** Docker with Compose v2 (`docker compose version`). On a Mac, Docker Desktop must be
  running.
- **For the feed server, tests, or running without Docker:** Python 3.11 or newer
  (`python3 --version`). On Debian or Ubuntu, `python3-venv` may need installing.
- Ports 8000 (service) and 9000 (feed) must be free.

No AI key is needed, and none is read.

## Run with Docker

```bash
docker compose up --build          # service on http://localhost:8000
```

Stop it with Ctrl+C. Data is kept in a Docker volume; `docker compose down -v` also deletes it.

## Load the supplied feed

In a second terminal, and leave it running:

```bash
python3 feed/server.py             # http://localhost:9000
```

In a third terminal, either run the supplied check, which first **resets all data**:

```bash
python3 samples/check.py           # needs the service and the feed
```

or call the service yourself:

```bash
curl -X POST localhost:8000/ingest -H 'Content-Type: application/json' \
     -d '{"feed_url": "http://localhost:9000"}'
curl localhost:8000/companies/KOVM/timeline
curl -X POST localhost:8000/chat -H 'Content-Type: application/json' \
     -d '{"session_id": "s1", "message": "What happened to Kovrin?"}'
```

Ingesting takes about ten seconds, because the supplied feed stalls and limits requests on purpose.

## Optional: Load live news from GDELT DOC 2.0

No API key is required. With the service running on port 8000:

```bash
curl -X POST localhost:8000/ingest/gdelt
curl -X POST localhost:8000/ingest/gdelt -H 'Content-Type: application/json' \
     -d '{"companies": [{"ticker": "AAPL", "name": "Apple", "aliases": ["Apple Inc"]}], "timespan": "7d", "max_records": 250}'
```

`max_records` is how many headlines to ask for (at most 250). Only those that name one of the companies are
stored, so `stored` is much smaller. Without a body, the seven companies in `app/gdelt.py` are used.

GDELT often answers "rate limited" for a while after earlier requests from the same address. The service then
waits and tries again, so a call can take a few minutes, and it returns 502 with nothing stored if GDELT keeps
refusing. Wait some minutes before trying again.

Or pass a GDELT DOC 2.0 URL directly to `POST /ingest`.

## Run without Docker

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
FEED_API_KEY=demo-key .venv/bin/uvicorn app.main:app --port 8000
```

## Configuration

Environment variables, all optional at startup:

| Variable | Meaning | Docker Compose |
|---|---|---|
| `FEED_API_KEY` | Sent to the feed as `X-Api-Key`. Without it the supplied feed answers 401 and `/ingest` returns 502 | `demo-key`, the public value from `API_CONTRACT.md`, unless you set another |
| `FEED_HOST_ALIAS` | Replaces `localhost` in `feed_url`, because inside a container that means the container | `host.docker.internal` |
| `DB_PATH` | Database file, default `data/news.db` | default, in a volume |

## Test

The tests need no Docker, no running service and no key. They start the supplied feed themselves on
a free port.

```bash
python3 -m venv .venv                              # once
.venv/bin/pip install -r requirements-dev.txt      # once
.venv/bin/python -m pytest
```

Expected: no failures, and 1 expected failure (`xfailed`) for a known gap: sarcasm.

## Evaluate

```bash
.venv/bin/python evals/run_unseen.py                   # the newest set, see below
.venv/bin/python evals/run_articles.py                 # 63 article cases
.venv/bin/python evals/run_chat.py                     # 90 conversations
.venv/bin/python evals/run_generalisation.py           # development set and second feed
.venv/bin/python evals/run_generalisation.py --blind   # former blind set
.venv/bin/python evals/run_generalisation.py --holdout # holdout, see below
```

**What the numbers mean.** The only honest estimate for new wording is the first run of `run_unseen.py`, on cases
written after the code was frozen: **18 of 30** articles and **23 of 30** messages. The command prints more now,
because those cases were then added to the classifier's training sentences and the chat rules were corrected.
All the other sets were used in the same way earlier, so they only show that nothing broke.

`run_generalisation.py` prints every failure and exits with code 1 if there is one, so that code is
expected for `--blind` and `--holdout`. [NOTES.md](NOTES.md) explains what each score means.

To serve the second feed to the running service, then ingest `http://localhost:9001`:

```bash
python3 feed/server.py --port 9001 --data evals/generalisation/second_feed.json
```

## Troubleshooting

- **`/ingest` returns 502:** the feed is not running, or `FEED_API_KEY` is wrong. Stored data is
  unchanged.
- **Port already in use:** stop the other program, or for the feed use `--port`.
