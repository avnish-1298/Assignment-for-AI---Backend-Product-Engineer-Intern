# Setup

Status: **Phase 4 (chat)**. Every endpoint in `API_CONTRACT.md` is implemented. `/ingest` reads
the feed and derives events and sentiment; `/chat` answers from them.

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
.venv/bin/python evals/run_articles.py    # article cases, with the known gaps
.venv/bin/python evals/run_chat.py        # chat conversations
.venv/bin/python evals/run_generalisation.py           # second feed: accuracy and every failure
.venv/bin/python evals/run_generalisation.py --blind   # the honest estimate for new wording
```

The generalisation set (`evals/generalisation/`) has its own companies and a second feed. Its
first run passed 72 of 94; the rules were then improved with it, so its score no longer says how
new wording fares. `evals/blind/` was written before those improvements and not used for them:
34 of 81 pass with the old rules and 51 of 81 with the new ones. It is deliberately hard, and
its failures are not in the pytest suite. To serve the second feed:

```bash
python3 feed/server.py --port 9001 --data evals/generalisation/second_feed.json
```

## Architecture

- `app/main.py`: HTTP endpoints only
- `app/schemas.py`: request and response shapes from the contract
- `app/feed.py`: feed client (authentication, pagination, rate limit, timeouts, retries)
- `app/articles.py`: record validation and HTML cleaning
- `app/ingest.py`: one ingestion run, including choosing between versions
- `app/intelligence/`: rules that find companies, events, sentiment and evidence quotes
- `app/chat/`: rules that understand a message, keep the session and word the answer
- `app/db.py`: SQLite schema, transactions, reads and writes
- `app/config.py`: environment settings

Articles and mentions are the source of truth; events are derived and can be rebuilt.
Deletions are stored per article **and** company, so deleting one company leaves a shared
article in place for the others. They last until `/reset`. Every read applies the same
visibility rule (`VISIBLE` in `app/db.py`), so all endpoints agree on what is hidden.

Mentions (what one article says about one company) and events are rebuilt from the stored
articles at the end of every ingest, in the same transaction. Corrections, withdrawals and
changed aliases therefore need no undo logic. The rules use no LLM and no key. Text that
reads like an instruction is dropped before any rule sees it. Every quote is a slice of the
cleaned body.

Values are in crore for money (Rs 85 lakh is 0.85), otherwise units or people. Percentages,
ranges and foreign currency give `null`. Known limits: one event per company per article,
Hindi in Devanagari script, irony, and phrasing outside the word lists (then `other`, neutral).

Chat checks safety first, then any question it asked earlier, then the companies and the
request. Replies are built only from stored rows and quotes. A deletion stores the exact
article and company pairs it showed (every word of the request must be understood or match an
article, otherwise chat asks which one); only a plain "yes" in the next message deletes them, and
any other message cancels. One write transaction covers the reply, the session and the deletion.

The feed allows 4 requests in 2 seconds, and all ingests in the process share one limiter
that keeps to it. Running several worker processes would need a limiter shared between them.

The feed is read completely before anything is stored, in one transaction. If a page still
fails after six attempts, `/ingest` returns 502 and the stored data is unchanged. `stored`
counts the distinct valid articles in the feed, withdrawn ones included. An invalid newer
version is reported in `rejected`, and the valid older version is kept.

`API_CONTRACT.md` does not say what an unknown ticker returns. The service uses the only
documented shape, with an empty list.
