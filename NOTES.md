# Notes

## Three decisions

**1. Rebuild everything derived, instead of patching it.** After each ingest, mentions and events are
derived again from the stored articles, in one transaction. A correction, a withdrawal or a changed
alias therefore needs no undo logic, and the order of arrival does not matter.
*Rejected:* updating events as articles arrive. It is faster, but every correction and withdrawal
needs its own reverse step.

**2. Record a deletion per article and company, as a tombstone.** One article can be about two
companies, so deleting it for one must not remove it for the other. The tombstone also stops the
next ingest from bringing the article back. It lasts until `/reset`.
*Rejected:* deleting the article row. It loses the other company's news, and the feed restores it.

**3. Read the whole feed before storing anything.** If a page still fails after six attempts,
`/ingest` returns 502 and the stored data is unchanged. No database lock is held during slow requests.
*Rejected:* storing page by page. A failure half way would leave a mixture that looks complete.

## Why rules only

There is one mode, rules, so there is no score for an LLM mode to compare it with. The LLM is never
called, for articles or for chat.

An optional LLM fallback was designed but not built:
- The service must work without a key, so the rules had to be complete first.
- It needs a cache, output checks, timeouts and its own unseen evaluation set to be trustworthy.
- It would send article and chat text to an outside provider.
- The brief prefers a smaller reliable solution to a broad fragile one.

The cost of this choice is known: rules only understand wording close to what they were given.

## Measured results

For the first three sets, the expected answers were written before the first run and never changed
afterwards. The last two grew together with the rules, so they show only that nothing broke.

| Set | Passed | What it shows |
|---|---|---|
| **Holdout** (`evals/holdout/`) | **39 of 79 (49.4%)** | Written after the rules were frozen, and not used to change them: the honest estimate for new wording |
| Former blind set (`evals/blind/`) | 80 of 81 | Scored 51 of 81 while unseen; later used to improve the rules |
| Development set (`evals/generalisation/`) | 94 of 94 | Scored 72 of 94 at first; later used to improve the rules |
| Article cases (`evals/article_cases.json`) | 61 of 63 | Written with the rules |
| Chat conversations (`evals/chat_cases.json`) | 90 of 90 | Written with the rules |

On the holdout:

| Metric | Right |
|---|---|
| Company identification | 41 of 42 |
| Event type | 25 of 40 |
| Event status | 39 of 40 |
| Value | 35 of 40 |
| Sentiment | 28 of 42 |
| Quote is exact | 41 of 41 |
| Chat intent | 38 of 54 |
| Chat company | 50 of 54 |
| Deletion conversations | 1 of 5 (nothing was wrongly deleted) |

The holdout has the same author as the rules, so cases by someone else could score differently.
[evals/REPORT.md](evals/REPORT.md) has the counting rules and every failure.

## Known limits

- **Unfamiliar wording** usually becomes event `other` with a neutral tone.
- **Wrong events** are rarer but worse. In the holdout, "bought Kestrel Dairy milk" was read as an
  acquisition, "is not recalling any cheese" as a confirmed recall, and "failed to win the contract"
  as an order win. They are left as they are, because fixing them would use up the holdout.
- **One event per company per article.** If an article has two, the second is lost.
- **Sarcasm** is read literally. **Hindi in Devanagari script** is not read.
- **Money** is given in crore. Percentages, ranges and foreign currency give `null`.
- **Chat** misses some requests, topics and advice questions in unusual wording. It then asks, or shows
  more news than needed. In the holdout it gave no advice, but failed to refuse three such questions.
- **Injection:** sentences that read like instructions to software are dropped. A false claim written
  as ordinary news cannot be told from a real one.
- `API_CONTRACT.md` does not define an unknown ticker; the service returns an empty list.

## Where an AI tool was wrong

AI tools were used to write this project. Two of their mistakes:

- **Deletion.** The first version did not make deletions last, so they could return when the feed was
  read again, and requests were not paced to the feed's limit. Review found both. Tombstones, a shared
  rate limiter and tests for each were added.
- **Accuracy.** After a round of rule changes, the improved set went from 51 to 80 of 81, which looked
  like success. The holdout showed the real gain: 38 to 39 of 79.

## Cost and latency per message

- **AI cost:** none, since no provider is called.
- **Chat latency:** median 3 ms and 95th percentile 4 ms, with 8,000 stored articles and 100 companies.
  Measured on an Apple M4 inside one process, 60 messages, so it excludes the network and Docker.
- **Deriving everything:** 2.1 seconds for 8,000 short generated articles across 100 companies, and 2.6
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
- Replies are built only from stored rows and quotes. Every quote is an exact slice of the cleaned body.
- A deletion needs a plain "yes" as the very next message in the same session. Anything else, such as
  "yes, wait", cancels it.
- No text leaves the machine except requests to the feed. Chat sessions store the last companies, the
  last intent and a pending question, which can include part of a message, until `/reset`.
- `demo-key` is the public value from the brief. No other key is in the repository.
- **Not safe to expose publicly as it is.** The endpoints have no login, so anyone who can reach port 8000
  can reset the data. `/ingest` also fetches any URL it is given and sends it the feed key; a public
  service would need an allow-list.
