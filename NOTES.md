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

## Rules first, a small classifier second, no LLM

**When an LLM is called: never.** There is one mode, with or without a key, so there is no second score to compare.

1. **Rules** read every article and message. They are precise, and each can be read and corrected.
2. **A classifier** (`app/intelligence/learned.py`) answers only when no rule finds an event in an article, or
   no word list finds a tone. It is naive Bayes over pieces of words (three to five letters), about 40 lines of
   plain Python. It learns from about 580 labelled sentences in `training/articles.txt` in a fraction of a second.
   It must beat "other" by a clear margin, chosen by cross-validation, or the answer stays "other". A text with too few familiar pieces is not judged at all.
3. **Chat** uses rules only. The same classifier was tried there and was worse (17 of 33 messages).

Why the classifier: I first added a second set of looser patterns. That took the old holdout from 58 to 79 of 79, but on
sentences it had never seen it found no more event types than before (14 of 40 both times). The patterns had only learned
my own test cases. The classifier found 34 of the same 40 in a first trial, so the patterns were deleted.

Also rejected: word-vector models (no better here, and up to a 500 MB download) and an LLM. An LLM would probably
understand new wording best. But it needs a key, timeouts, checks on its output and a cache, it sends text to another
company, and I could not have measured it without a key.

## Measured results

**On unseen cases.** Each round was written after the code it tests was frozen, and these are first runs:

| | Round 2, before the classifier | Round 2 | Round 3, before | Round 3 | Rounds 2 and 3 |
|---|---|---|---|---|---|
| Article: event, tone and figure all right | 12 of 30 | **18 of 30** | 42 of 45 | **42 of 45** | 60 of 75 (80%) |
| Event type | 15 of 30 | 22 of 30 | 43 of 45 | 43 of 45 | 65 of 75 (87%) |
| Tone | 16 of 30 | 22 of 30 | 43 of 45 | 42 of 45 | 64 of 75 (85%) |
| Main figure | 27 of 30 | 28 of 30 | 44 of 45 | 44 of 45 | 72 of 75 (96%) |
| Chat intent | 22 of 30 | **23 of 30** | 43 of 45 | **44 of 45** | 67 of 75 (89%) |

"Before" is commit `231b037`. Round 2 has deliberately unusual wording and round 3 ordinary news wording. So the rules were
already good at ordinary news, and the classifier helps with the unusual. The combined figure depends on this mix: a
feed with stranger wording scores nearer to round 2. The rounds are small and have the same author as the code.

Round 2 was used afterwards: its sentences became training examples and some chat rules were fixed. So the script prints more
for it now. One rule was also added after its first run: the classifier ignores texts too unlike its training
sentences, because it guessed wildly on real headlines. That cost one article (19 became 18), which the table includes.
Round 1 tested earlier attempts and led to the classifier; it is not counted.

**On sets that were used to improve the code**, which only shows that nothing broke:

| Set | While unseen | Now |
|---|---|---|
| Holdout (`evals/holdout/`) | 39 of 79 | 78 of 79 |
| Former blind set (`evals/blind/`) | 51 of 81 | 80 of 81 |
| Development set (`evals/generalisation/`) | 72 of 94 | 94 of 94 |
| Article cases (`evals/article_cases.json`) | written with the rules | 62 of 63 |
| Chat conversations (`evals/chat_cases.json`) | written with the rules | 90 of 90 |

[evals/REPORT.md](evals/REPORT.md) has the counting rules and the failures.

## Known limits

- **Unfamiliar wording** can become event `other` with a neutral tone, or a wrong guess. In cross-validation the
  classifier turned about one in five ordinary sentences into an event. An example it got wrong is "getting rid of 350
  warehouse hands", which it called a fire.
- **Wrong events** are rarer but worse. Three kinds were found and fixed: a word in the company's own name
  ("bought Kestrel Dairy milk"), a denied event ("is not recalling"), and an event that never happened
  ("failed to win"). Negation is read only within a few words, so a longer sentence can still fool it.
- **Two events in one article** are only separated when the text says so ("separately", "also"). Otherwise the
  second is lost, because two sentences usually tell one story. A third event is always lost.
- **Sarcasm** is read literally. **Hindi in Devanagari script** is not read.
- **Money** is given in crore. Percentages, ranges and foreign currency give `null`.
- **GDELT** gives headlines only, so the headline is also used as the body. The rules were made for plain news sentences, so
  on real headlines many events are `other` and some are wrong: "10 Reasons To Buy Tesla Cybertruck" becomes an acquisition.
  GDELT also refuses requests for some minutes at a time.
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

A second one is the looser patterns described above. The AI tool that wrote them reached 100% on my old test sets, which
looked like success until sentences it had not seen showed no gain at all.

## Cost and latency per message

- **AI cost:** none, since no provider is called.
- **Chat latency:** median 2 ms and 95th percentile 3 ms, with 8,000 stored articles and 100 companies.
  Measured on an Apple M4 inside one process, 60 messages, so it excludes the network and Docker.
- **Deriving everything:** 3.2 seconds for 8,000 short generated articles across 100 companies, and 4.0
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
- No text leaves the machine except requests to the feed, or to GDELT when `/ingest/gdelt` is called. Chat sessions store the last companies, the
  last intent and a pending question, which can include part of a message, until `/reset`.
- `demo-key` is the public value from the brief. No other key is in the repository.
- **Not safe to expose publicly as it is.** The endpoints have no login, so anyone who can reach port 8000
  can reset the data. `/ingest` also fetches any URL it is given and sends it the feed key; a public
  service would need an allow-list.
