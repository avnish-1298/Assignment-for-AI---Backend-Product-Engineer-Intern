"""One article in, one Mention per company out."""
import re
from typing import NamedTuple

from app.intelligence import classify, figures, sentiment
from app.intelligence.companies import CompanyIndex, Names
from app.intelligence.text import Span, is_instruction, sentences

# Joins two clauses about different companies. A comma or "and" only counts directly
# before the next name, since it also joins ordinary words ("supply and service deal").
STRONG_JOIN = re.compile(r";|\b(?:while|whereas|but|however)\b", re.I)
WEAK_JOIN = re.compile(r"(?:,\s*(?:and\s+|as\s+)?|\s(?:and|as)\s+)(?:\w+\s+)?$", re.I)
NEW_TOPIC = re.compile(r"^\W*(?:separately|meanwhile|elsewhere|in other news)\b"
                       r"(?!,? (?:it|the (?:company|firm|group))\b)", re.I)
# The other side of an order: "won an order from X", "X awarded a contract to Y".
AWARDS = re.compile(r"\s*(?:has |have )?awarded\b.*\bto\s+$", re.I)
CUSTOMER = re.compile(r"\b(?:from|with)\s+(?:\w+\s+){0,2}$", re.I)


# The company lends its name or address to something else.
NAMESAKE = re.compile(r"\s+(?:Trophy|Cup|Marathon|Stadium|Arena|League|Tournament|Championship|Grand Prix|"
                      r"Scholarship|Festival|Auditorium|Chowk)\b")
LANDMARK = re.compile(r"\b(?:near|opposite|outside|behind|beside|next to|in front of)\s+(?:the\s+|a\s+)?$",
                      re.I)
SPONSOR = re.compile(r"\bsponsor(?:s|ed|ing|ship)?\b", re.I)


class Mention(NamedTuple):
    """Field names match the columns of the mentions table."""
    ticker: str
    event_type: str
    status: str
    value: float | None
    is_correction: bool
    sentiment: str
    quote: str
    # An event the article reports besides the main one: "Separately, it recalled ...".
    second: "Second | None" = None


class Second(NamedTuple):
    event_type: str
    status: str
    value: float | None
    quote: str


class Part(NamedTuple):
    """Exact words of the body that concern these companies."""
    span: Span
    tickers: frozenset[str]
    customers: frozenset[str] = frozenset()  # named only as the other side of a deal


def extract(headline: str, body: str, index: CompanyIndex) -> list[Mention]:
    spans = [s for s in sentences(body) if not is_instruction(s.of(body))]
    if not spans:
        return []
    headline = "" if is_instruction(headline) else headline
    texts = [headline, *(s.of(body) for s in spans)]
    resolved = index.resolve(texts)
    # The rules read a copy with the names blanked out, because "Larkspur Bank" is not a
    # bank being bought. Lengths are kept, so positions in the copy fit the original.
    hidden = [_hide_names(text, found, index) for text, found in zip(texts, resolved)]
    plain = list(body)
    for span, text in zip(spans, hidden[1:]):
        plain[span.start:span.end] = text
    plain = "".join(plain)
    head_names, *names = [_without_passing(text, found, blank)
                          for text, found, blank in zip(texts, resolved, hidden)]
    labelled = bool(classify.CORRECTION_LABEL.search(headline)) and not head_names.found
    head_parts = _split(Span(0, len(headline), 0), headline, head_names) if headline else []
    parts = _assign(body, spans, names, head_names)

    mentions, tickers = [], sorted({t for part in parts for t in part.tickers})
    for ticker in tickers:
        own = [part for part in parts if ticker in part.tickers]
        # A headline about several companies is only used where it separates them.
        head = [p.span.of(hidden[0]) for p in head_parts if p.tickers == {ticker}]
        mention = _describe(ticker, own, head, body, plain)
        # A headline such as "Correction" names nobody. It belongs to the only company, or
        # to the one whose sentence replaces a figure.
        if labelled and (len(tickers) == 1 or any(
                figures.replaced_values(part.span.of(plain)) for part in own)):
            mention = mention._replace(is_correction=True)
        mentions.append(mention)
    return mentions


def _hide_names(text: str, names: Names, index: CompanyIndex) -> str:
    """The text with each company name replaced by a made-up name of the same length."""
    spans = [(start, end) for start, end, _ in names.found]
    spans += [(m.start, m.end) for m in index.matches(text) if not m.is_alias]
    for start, end in spans:
        text = text[:start] + "Q" + "q" * (end - start - 1) + text[end:]
    return text


def _without_passing(text: str, names: Names, plain: str) -> Names:
    """Drop names that only sponsor, title or locate the story. The sentence then counts
    as unclear, so that it is not credited to another company either."""
    sponsoring = SPONSOR.search(text) and classify.event_type([plain])[0] in ("order_win", "other")
    kept = [(start, end, ticker) for start, end, ticker in names.found
            if not (sponsoring or NAMESAKE.match(text[end:]) or LANDMARK.search(text[:start]))]
    return Names(kept, names.unclear or len(kept) < len(names.found))


def _assign(body: str, spans: list[Span], names: list[Names], head: Names) -> list[Part]:
    """Decide which companies each sentence is about."""
    everyone = {t for n in (head, *names) for _, _, t in n.found}
    in_body = any(n.found or n.unclear for n in names)
    in_head = {t for _, _, t in head.found}
    parts, previous = [], frozenset()
    for span, name in zip(spans, names):
        if name.found:
            split = _split(span, body, name)
            parts += split
            previous = split[-1].tickers if len({p.tickers for p in split}) == 1 else frozenset()
            continue
        # A sentence without a name continues the story, unless it might be about
        # someone else.
        if name.unclear or NEW_TOPIC.match(span.of(body)):
            previous = frozenset()
            continue
        if not in_body and len(in_head) == 1:
            owner = frozenset(in_head)
        elif len(everyone) == 1 and in_body and not any(n.unclear for n in names):
            owner = frozenset(everyone)
        else:
            owner = previous if len(previous) == 1 else frozenset()
        if owner:
            parts.append(Part(span, owner))
    return parts


def _split(span: Span, text: str, names: Names) -> list[Part]:
    """Cut a sentence where it moves from one company to the next."""
    sentence, cuts = span.of(text), [0]
    for (_, end, first), (start, _, second) in zip(names.found, names.found[1:]):
        between = sentence[end:start]
        joins = list(STRONG_JOIN.finditer(between)) or list(WEAK_JOIN.finditer(between))
        # "A and B both fell": nothing is said about A before the join, so do not cut.
        if first != second and joins and re.search(r"\w", between[:joins[-1].start()]):
            cuts.append(end + joins[-1].start())
    parts = []
    for start, end in zip(cuts, [*cuts[1:], len(sentence)]):
        here = [n for n in names.found if start <= n[0] < end]
        if not here:
            continue
        # Drop the joining word, keeping the rest exactly as written.
        lead = re.match(r"[\s,;]*(?:(?:while|whereas|but|however|and|as)\b[\s,]*)?",
                        sentence[start:end], re.I).end() if start else 0
        customers = {t for s, _, t in here[1:] if t != here[0][2]
                     and CUSTOMER.search(sentence[start:s])}
        if len(here) > 1 and AWARDS.match(sentence[here[0][1]:here[1][0]]):
            customers = {here[0][2]}
        parts.append(Part(Span(span.start + start + lead,
                               span.start + start + len(sentence[start:end].rstrip(" ,;")), span.line),
                          frozenset(t for *_, t in here), frozenset(customers)))
    return parts


def _describe(ticker: str, own: list[Part], head: list[str], body: str, plain: str) -> Mention:
    """`plain` is the body without company names. Quotes are always cut from the body."""
    texts = [part.span.of(plain) for part in own]
    # The body decides where it can, because evidence must come from the body.
    kind, where = classify.event_type([*head, *texts])
    if kind == "other":  # guessed from the body only, because evidence must be quotable
        kind, where = classify.guess_event_type(texts)
        where = None if where is None else where + len(head)
    if where is not None and where < len(head):
        in_body = [i for i, text in enumerate(texts) if classify.event_type([text])[0] == kind]
        event = in_body[0] if in_body else 0
    else:
        event = where - len(head) if where is not None else 0
    if kind in ("order_win", "other") and all(ticker in part.customers for part in own):
        # Someone else won the order. A merger, in contrast, is news for both sides.
        return Mention(ticker, "other", "confirmed", None, False, "neutral", own[0].span.of(body))
    status = classify.status(kind, texts[event], [*head, *texts])
    corrected = classify.is_correction([*head, *texts])

    others = [text for i, text in enumerate(texts) if i != event]
    value = figures.main_value(kind, texts[event], [*others, *head])
    if value is None and kind == "results":
        value = figures.table_value(texts) or _table_after_heading(own, body)

    mood, quote = _sentiment(kind, status, own, texts, event, body)
    return Mention(ticker, kind, status, value, corrected, mood, quote,
                   _second_event(kind, event, own, texts, body))


# Two sentences often tell one story ("... recalled cars. A regulator is investigating"),
# so a second event is only believed when the article itself says that it is another one.
APART = re.compile(r"^\W*(?:separately|meanwhile|elsewhere|in other news|in a separate \w+|on another front|unrelated)\b",
                   re.I)
ALSO = re.compile(r"\balso\b", re.I)


def _second_event(kind: str, event: int, own: list[Part], texts: list[str], body: str) -> Second | None:
    apart = bool(ALSO.search(texts[event]) or APART.search(texts[event]))
    for i, text in enumerate(texts):
        other, _ = classify.event_type([text], background_too=False)
        if i == event or other in ("other", kind) or _is_customer(own[i]):
            continue
        # "The regulator also asked questions" comments on the main event.
        if APART.search(text) or (apart or ALSO.search(text)) and "regulatory" not in (kind, other):
            return Second(other, classify.status(other, text, [text]),
                          figures.main_value(other, text, []), own[i].span.of(body))
    return None


def _is_customer(part: Part) -> bool:
    return bool(part.tickers) and part.tickers <= part.customers


def _table_after_heading(own: list[Part], body: str) -> float | None:
    """A table's heading names no company, so look it up in the body itself."""
    lines = body.split("\n")
    mine = {part.span.line for part in own}
    return figures.table_value([line for i, line in enumerate(lines)
                                if i in mine or figures.HEADING_UNIT.search(line)])


def _sentiment(kind: str, status: str, own: list[Part], texts: list[str], event: int,
               body: str) -> tuple[str, str]:
    if status == "denied":  # nothing happened, whatever words the denial repeats
        return "neutral", own[event].span.of(body)
    tones = [sentiment.tone(text) for text in texts]
    for i, text in enumerate(texts):  # a second event in the article counts as well
        its_kind = kind if i == event else classify.event_type([text], background_too=False)[0]
        if its_kind in sentiment.BASE and (i == event or classify.status(its_kind, text, [text]) != "denied"):
            tones[i] = tones[i] | {sentiment.BASE[its_kind]}
    overall = set().union(*tones)
    # No rule sees a tone. Plain figures and deals are neutral, so those are not guessed.
    if not overall and kind not in ("results", "acquisition"):
        tones[event] = sentiment.guess(texts[event])
        overall = tones[event]
    if not overall:
        return "neutral", own[event].span.of(body)
    complete = [i for i, found in enumerate(tones) if found == overall]
    if complete:
        best = event if event in complete else complete[0]
        return sentiment.label(overall), own[best].span.of(body)
    # Mixed over several sentences: quote through both when nothing else is between.
    first, second = next((i, j) for j in range(len(tones)) for i in range(j)
                         if tones[i] | tones[j] == overall)
    a, b = own[first].span, own[second].span
    if second == first + 1 and a.line == b.line and not body[a.end:b.start].strip():
        return "mixed", body[a.start:b.end]
    return "mixed", own[event if tones[event] else first].span.of(body)
