# Notes

## Three decisions

**1. I rebuild events after every ingest instead of updating them.** The stored articles are the only
source of truth. After each ingest, everything derived from them is thrown away and worked out again in
one transaction. If an article is corrected or withdrawn, I don't need code to undo its old effect, and
it doesn't matter in which order articles arrive. I rejected updating events one article at a time. It
would be faster, but every kind of change would need its own undo step. The price is that ingest gets
slower as the data grows.

**2. I record a deletion instead of removing the article.** One article can be about two companies, so
deleting it for one must leave it for the other. I store the pair (article, company) in a `deletions`
table, and every query that shows news skips those pairs until `/reset`. I rejected deleting the article
row, because the other company would lose its news and the next ingest would bring the article back.

**3. I read the whole feed before I store anything.** If a page still fails after six attempts, `/ingest`
returns 502 and the old data stays as it was. I rejected saving page by page, because a failure half way
would leave a mix of old and new data that looks complete. The price is that the whole feed has to fit in
memory.

## Why rules only

The service never calls an LLM, for articles or for chat. There is only one mode, so I have no second
score to compare it with.

I had a design for an optional LLM fallback, but decided not to build it. The service has to work without
a key, so the rules were needed anyway. An LLM would also need timeouts, checks on its output, a cache and
new unseen test cases before I could trust it, and it would send article and chat text to another company.

I know what this costs: the rules only understand wording close to what they were written for.

## Measured results

Every set has now been used to change the rules, so the current scores show only that nothing broke. For
the first three, the expected answers were written before the first run and never changed. Their
score while unseen is what says something about new wording.

| Set | While unseen | Now |
|---|---|---|
| Holdout (`evals/holdout/`) | **39 of 79 (49.4%)** | 58 of 79 |
| Former blind set (`evals/blind/`) | 51 of 81 | 80 of 81 |
| Development set (`evals/generalisation/`) | 72 of 94 | 94 of 94 |
| Article cases (`evals/article_cases.json`) | written with the rules | 61 of 63 |
| Chat conversations (`evals/chat_cases.json`) | written with the rules | 90 of 90 |

**39 of 79 is the last honest estimate for new wording.** It is the score of commit `2e1dc11`.
After that I changed the rules again, using the holdout failures. I can't say how much this helped on
unseen wording without a new set.

The former blind set shows why the unseen scores matter more. After one round of changes it went from 51 to 80 of 81, but on the holdout, which was still unseen, the same changes only
moved the score from 38 to 39 of 79.

On the holdout:

| Metric | While unseen | Now |
|---|---|---|
| Company identification | 41 of 42 | 42 of 42 |
| Event type | 25 of 40 | 26 of 40 |
| Event status | 39 of 40 | 40 of 40 |
| Value | 35 of 40 | 36 of 40 |
| Sentiment | 28 of 42 | 32 of 42 |
| Quote is exact | 41 of 41 | 42 of 42 |
| Chat intent | 38 of 54 | 48 of 54 |
| Chat company | 50 of 54 | 52 of 54 |
| Deletion conversations | 1 of 5 (nothing wrongly deleted) | 4 of 5 |

All sets have the same author as the rules, so cases by someone else could score differently.
[evals/REPORT.md](evals/REPORT.md) has the counting rules and every failure.

## Known limits

- **Unfamiliar wording** usually becomes event `other` with a neutral tone.
- **Wrong events** are rarer but worse. Three kinds were found and fixed: a word in the company's own name
  ("bought Kestrel Dairy milk"), a denied event ("is not recalling"), and an event that never happened
  ("failed to win"). Negation is read only within a few words, so a longer sentence can still fool it.
- **One event per company per article.** If an article has two, the second is lost.
- **Sarcasm** is read literally. **Hindi in Devanagari script** is not read.
- **Money** is given in crore. Percentages, ranges and foreign currency give `null`.
- **Chat** misses some requests, topics and advice questions in unusual wording. It then asks, or shows
  more news than needed. Refusals also depend on wording. If one is missed, the user gets recorded news
  or a question back, because there is no code that writes advice.
- **Long messages:** chat reads only the first 1,000 characters. A longer reply to a deletion question
  never deletes anything.
- **A deletion question has no time limit.** It waits for the next message in that session.
- **Injection:** sentences that read like instructions to software are dropped. A false claim written
  as ordinary news cannot be told from a real one.
- `API_CONTRACT.md` does not define an unknown ticker; the service returns an empty list.

## Where an AI tool was wrong

I used AI tools to write this project. The mistake I would point to is in deletion. The first version
recorded deletions and hid them from the sentiment list, but the timeline query never looked at them, so
a deleted article still showed up there. It came out when I asked for deletion to be checked again after a
second ingest. The fix was one shared condition (`VISIBLE` in `app/db.py`) that every query showing news
uses, with tests for both endpoints.

## Cost and latency per message

- **AI cost:** none, since no provider is called.
- **Chat latency:** median 3 ms and 95th percentile 4 ms, with 8,000 stored articles and 100 companies.
  Measured on an Apple M4 inside one process, 60 messages, so it excludes the network and Docker.
- **Deriving everything:** 2.3 seconds for 8,000 short generated articles across 100 companies, and 2.7
  seconds across 10. Real articles are longer and will take more.

## What breaks at 1 lakh (100,000) articles

This was not tested. From the measurements and the code, in the order I expect:

1. **Reading the feed.** At 6 articles a page and 4 requests in 2.1 seconds, 100,000 articles need about
   16,700 requests, or roughly 2.4 hours, inside one HTTP request. It needs a background job, saved
   progress, and a feed that can send only what changed.
2. **The write lock.** Every ingest derives all articles again while holding it. Chat also writes and waits
   at most 10 seconds, so a longer rebuild would make chat fail. Only companies with changed articles
   should be derived again.
3. **Event merging.** Each report is compared with every earlier event of its company, so a company with
   very many articles gets slow. Comparing only within the 90-day window would limit that.
4. **Memory.** The whole feed is held in memory before it is stored.
5. **More than one process.** The rate limiter lives in one process and SQLite allows one writer. Several
   workers would need a shared limiter and a server database such as PostgreSQL.

## Security and privacy

- Article text and messages are untrusted. Rules read them; nothing in them is executed, and SQL uses
  parameters for every value.
- Facts in a reply come only from stored articles, and every quote is an exact slice of the cleaned body.
  The rest is fixed text, except that a reply can repeat the user's own words, for example "I have no
  company called X".
- I delete only after a clear yes, such as "yes" or "yes, delete them", as the very next message in the same
  session. Any other reply drops the request and deletes nothing: "yes, wait", "yes, but only the old
  ones", a new question, or a reply over 1,000 characters, even if it starts with "yes".
- No text leaves the machine except requests to the feed. Chat sessions store the last companies, the
  last intent and a pending question, which can include part of a message, until `/reset`.
- `demo-key` is the public value from the brief. No other key is in the repository.
- **Not safe to expose publicly as it is.** The endpoints have no login, so anyone who can reach port 8000
  can reset the data. `/ingest` also fetches any URL it is given and sends it the feed key; a public
  service would need an allow-list.
