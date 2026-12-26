"""Word the answers. Every fact comes from the rows passed in; nothing is inferred."""
from collections import Counter
from collections.abc import Sequence

MAX_SHOWN = 8  # newest first, to keep a reply readable
MAX_TEXT = 400  # characters of one article

KINDS = {"results": "financial results", "recall": "product recall", "order_win": "order win",
         "regulatory": "regulatory news", "layoffs": "layoffs", "acquisition": "acquisition",
         "fire": "fire", "other": "other news"}
STATUSES = {"confirmed": "reported as confirmed", "rumour": "an unconfirmed rumour",
            "denied": "denied"}
NOT_ADVICE = "This describes news coverage only and is not investment advice."


def amount(event: dict) -> str:
    """Only name a unit the event type settles: an order may be in crore or in units."""
    value = event["value"]
    if value is None:
        return ""
    unit = {"results": " crore", "acquisition": " crore", "regulatory": " crore",
            "recall": " units", "layoffs": " people"}.get(event["event_type"], "")
    return f", main figure {value:,}{unit}"


def event_line(event: dict, mentions: dict[str, dict]) -> str:
    """One event with the quote that best supports its current figure."""
    best = max((mentions[i] for i in event["article_ids"]),
               key=lambda m: (m["is_correction"], m["published_at"]))
    return (f"{event['date']}: {KINDS[event['event_type']]}, {STATUSES[event['status']]}"
            f"{amount(event)}. \"{_quote(best, event['event_type'])}\" ({', '.join(event['article_ids'])})")


def _quote(mention: dict, kind: str) -> str:
    """The sentence about this event, in case the article reports two."""
    second = mention.get("second")
    return second["quote"] if second and second["event_type"] == kind else mention["quote"]


def timeline(name: str, events: Sequence[dict], mentions: dict[str, dict], note: str = "") -> str:
    lines = [f"- {event_line(event, mentions)}" for event in events[:MAX_SHOWN]]
    more = len(events) - len(lines)
    if more > 0:
        lines.append(f"- and {more} older event{'s' * (more > 1)}")
    return "\n".join([f"{note}{name}, newest first:", *lines])


def details(name: str, rows: Sequence[dict], note: str = "") -> str:
    """What each article says. One that covers several companies is only quoted."""
    lines = []
    for row in rows[:MAX_SHOWN]:
        text = row["quote"] if row["companies"] > 1 else row["body_text"]
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT].rsplit(" ", 1)[0] + "..."
        source = f"{row['source']}, " if row["source"] else ""
        lines.append(f"- {row['published_at'][:10]}: {row['headline']} ({source}{row['article_id']}): "
                     f"\"{text}\"")
    if len(rows) > MAX_SHOWN:
        lines.append(f"- and {len(rows) - MAX_SHOWN} more articles")
    return "\n".join([note or f"The articles on {name} in detail, newest first:", *lines])


def which_article(name: str, rows: Sequence[dict], why: str) -> str:
    """Ask for an exact article instead of guessing which one to delete."""
    lines = [f"- {row['article_id']} \"{row['headline']}\" ({row['published_at'][:10]})"
             for row in rows[:MAX_SHOWN]]
    if len(rows) > MAX_SHOWN:
        lines.append(f"- and {len(rows) - MAX_SHOWN} older articles")
    return "\n".join([f"{why} Nothing was deleted. These are recorded for {name}:", *lines,
                      f"Tell me which one, for example \"delete article {rows[0]['article_id']} "
                      f"for {name}\"."])


def nothing(name: str, kinds: Sequence[str], recorded: Sequence[dict]) -> str:
    if not kinds or not recorded:
        return f"I have no recorded news for {name}."
    wanted = " or ".join(KINDS[kind] for kind in kinds)
    others = ", ".join(dict.fromkeys(KINDS[event["event_type"]] for event in recorded))
    return f"I have no recorded {wanted} for {name}. What I do have: {others}."


def tally(moods: Sequence[dict]) -> str:
    counts = Counter(mood["sentiment"] for mood in moods)
    return ", ".join(f"{counts[label]} {label}"
                     for label in ("positive", "negative", "neutral", "mixed") if counts[label])


def overall(moods: Sequence[dict]) -> str:
    counts = Counter(mood["sentiment"] for mood in moods)
    top = [label for label, count in counts.items() if count == max(counts.values())]
    if len(counts) == 1:
        return top[0]
    if len(top) == 1 and top[0] != "mixed":
        return f"mostly {top[0]}"
    if set(top) == {"neutral", "positive"} or set(top) == {"neutral", "negative"}:
        return " to ".join(sorted(top, key=("neutral", "positive", "negative").index))
    return "mixed"


def sentiment(name: str, moods: Sequence[dict], asked: str | None,
              kinds: dict[str, str] | None = None) -> str:
    """`moods` are newest first; `asked` limits the evidence to one label. `kinds` gives the
    event type of each article, to say what the tone is about."""
    shown = [mood for mood in moods if mood["sentiment"] == asked] if asked else moods
    head = (f"News on {name} is {overall(moods)}: {tally(moods)}"
            f" ({len(moods)} article{'s' * (len(moods) > 1)}).")
    if not shown:
        return f"{head} None of it is {asked}."
    about = {i: f" ({KINDS[kind]})" for i, kind in (kinds or {}).items()}
    lines = [f"- {mood['sentiment']}{about.get(mood['article_id'], '')}: \"{mood['quote']}\" ({mood['article_id']})"
             for mood in shown[:MAX_SHOWN]]
    if len(shown) > MAX_SHOWN:
        lines.append(f"- and {len(shown) - MAX_SHOWN} older articles")
    return "\n".join([f"{head} Evidence:", *lines])


def comparison(rows: Sequence[tuple[str, Sequence[dict], Sequence[dict], dict]],
               asked: str | None) -> str:
    """Rows are (name, events newest first, moods, mentions)."""
    lines = []
    for name, events, moods, mentions in rows:
        if not moods:
            lines.append(f"- {name}: no recorded news.")
            continue
        lines.append(f"- {name}: {len(moods)} article{'s' * (len(moods) > 1)}, "
                     f"{len(events)} event{'s' * (len(events) > 1)}. Sentiment: {tally(moods)}. "
                     f"Latest event: {event_line(events[0], mentions)}")
    if asked:
        counts = {name: sum(m["sentiment"] == asked for m in moods) for name, _, moods, _ in rows}
        best = max(counts.values())
        leaders = [name for name, count in counts.items() if count == best]
        if not best:
            lines.append(f"None of them has {asked} news.")
        elif len(leaders) == 1:
            lines.append(f"{leaders[0]} has the most {asked} articles ({best}).")
        else:
            lines.append(f"{' and '.join(leaders)} have the same number of {asked} articles ({best}).")
    lines.append(f"More articles mean more coverage, not better news. {NOT_ADVICE}")
    return "\n".join(["Comparison of recorded news:", *lines])


def confirm_deletion(items: Sequence[tuple[str, str, str]]) -> str:
    """Items are (article_id, company name, headline)."""
    lines = [f"- {article_id} \"{headline}\", for {name}" for article_id, name, headline in items]
    count = f"{len(items)} article{'s' * (len(items) > 1)}"
    return "\n".join([f"This will remove {count}:", *lines,
                      "Other companies named in the same articles keep them. "
                      "Reply \"yes\" to delete or \"no\" to keep them."])
