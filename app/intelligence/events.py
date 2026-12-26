"""Merge what several articles say about one company into real-world events."""
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from app.intelligence import figures

COPY_DAYS = 30         # a reprint of the same text
RETELL_DAYS = 14       # another outlet's version, same figure
SIMILAR_DAYS = 7       # another outlet's version, no figure to compare
FOLLOW_UP_DAYS = 90    # a denial, correction or confirmation of an earlier story

STOPWORDS = set("""the and for with that this its has have was were will from said says are
 been after over into out than not but also about which their they who had may can company
 syndicated agency copy reported report reports announced statement monday tuesday wednesday
 thursday friday saturday sunday crore lakh correction""".split())
CALENDAR = set("""monday tuesday wednesday thursday friday saturday sunday january february march
 april may june july august september october november december""".split())
# Different words for one thing, so that another outlet's version is recognised.
SAME = {word: words.split()[0] for words in (
    "job jobs employee employees worker workers staff laid lay layoff layoffs cut cuts cutting sacked "
    "retrenched workforce headcount",
    "recall recalled recalling recalls withdraw withdrew withdrawn withdrawing pulled pulling",
    "buy buys buying bought acquire acquired acquires acquiring acquisition purchase purchased takeover",
    "fire fires blaze flames", "probe investigation inquiry enquiry investigating",
    "approval approved approves clearance cleared", "plant plants factory unit mill facility",
    "order orders contract contracts deal tender") for word in words.split()}
GENERIC = {"unit", "product", "item", "piece", "vehicle", "device", "appliance", "good", "wheeler",
           "crore", "lakh", "rupee"}
PERIOD = re.compile(r"\bq[1-4]\b|\b(?:january|february|march|april|may|june|july|august|september|"
                    r"october|november|december)(?= quarter)|\bfy\s?'?\d{2,4}\b", re.I)


class Report(NamedTuple):
    """One mention, with the article text needed to compare stories."""
    article_id: str
    event_type: str
    status: str
    value: float | None
    is_correction: bool
    published_at: str
    text: str


@dataclass
class Event:
    event_type: str
    status: str
    value: float | None
    date: str
    article_ids: list[str] = field(default_factory=list)
    is_corrected: bool = False
    values: set[float] = field(default_factory=set)  # every figure reported so far
    stories: list["Story"] = field(default_factory=list)


class Story(NamedTuple):
    when: datetime
    words: frozenset[str]
    names: frozenset[str]
    periods: frozenset[str]
    percents: frozenset[str]
    goods: frozenset[str]  # what the main figure counts, such as "scooter"


def consolidate(reports: Iterable[Report], company_names: Iterable[str] = ()) -> list[Event]:
    """Replay the reports in time order. Anything uncertain becomes its own event."""
    known = {w.lower() for name in company_names for w in re.findall(r"\w+", name)}
    timed = sorted(((_moment(r.published_at), r.is_correction, r.article_id, r) for r in reports),
                   key=lambda item: item[:3])
    events: list[Event] = []
    for when, _, _, report in timed:
        story = _story(when, report, known)
        event = _find(events, report, story)
        if event is None:
            event = Event(report.event_type, report.status, report.value,
                          datetime.fromisoformat(report.published_at).date().isoformat())
            events.append(event)
        else:
            _update(event, _in_terms_of(event, report))
        event.article_ids.append(report.article_id)
        event.stories.append(story)
        event.values |= figures.replaced_values(report.text) if report.is_correction else set()
        if report.value is not None:
            event.values.add(report.value)
    return events


def _in_terms_of(event: Event, report: Report) -> Report:
    """A correction may say only "the correct figure is 700", so its own text does not
    show what is counted. The event it corrects does."""
    if report.is_correction and report.value is None:
        return report._replace(value=figures.stated_correction([report.text], event.event_type))
    return report


def _find(events: list[Event], report: Report, story: Story) -> Event | None:
    if report.is_correction or report.status == "denied":
        return _find_earlier_claim(events, report, story)
    same = [e for e in events if e.event_type == report.event_type
            and _same_story(e, report, story)]
    return max(same, key=lambda e: _overlap(e, story), default=None)


def _find_earlier_claim(events: list[Event], report: Report, story: Story) -> Event | None:
    """What a correction or denial refers to. It always answers something earlier, so
    the wording may differ more than between two copies of one story."""
    recent = [e for e in events if _gap(e, story) <= timedelta(days=FOLLOW_UP_DAYS)
              and not _conflict(e, story)]
    same = [e for e in recent if e.event_type == report.event_type]
    if report.is_correction:
        old = figures.replaced_values(report.text)
        exact = [e for e in same or recent if e.values & old]
        choices = exact or [e for e in same if e.event_type not in ("other", "results")
                            or _overlap(e, story) >= 0.5]
    else:
        choices = [e for e in same if e.status != "confirmed" or _overlap(e, story) >= 0.5]
        if not choices:  # "called the report baseless" may not say what kind of event it was
            rumours = [e for e in recent if e.status == "rumour"
                       and (report.event_type == "other" or _overlap(e, story) >= 0.3)]
            choices = rumours if len(rumours) == 1 else []
    return max(choices, key=lambda e: (_overlap(e, story), e.stories[-1].when), default=None)


def _same_story(event: Event, report: Report, story: Story) -> bool:
    if _conflict(event, story):
        return False
    gap, overlap = _gap(event, story), _overlap(event, story)
    both_valued = report.value is not None and bool(event.values)
    follows_rumour = (event.status != "confirmed" and gap <= timedelta(days=FOLLOW_UP_DAYS)
                      and overlap >= 0.4)
    if both_valued and report.value not in event.values:
        return follows_rumour and report.status == "confirmed"  # the terms may change
    if follows_rumour:
        return True
    if overlap >= 0.8:
        return gap <= timedelta(days=COPY_DAYS)
    if both_valued:
        # Equal profits can be a coincidence; the same number of jobs or pumps within
        # days is not, unless the places or goods differ (checked above).
        needed = 0.25 if event.event_type == "results" else 0.1
        return overlap >= needed and gap <= timedelta(days=RETELL_DAYS)
    # One company rarely has two fires or recalls within days, so accept looser wording.
    needed = 0.35 if event.event_type in ("fire", "recall") else 0.5
    return overlap >= needed and gap <= timedelta(days=SIMILAR_DAYS)


def _update(event: Event, report: Report) -> None:
    if report.is_correction and report.value is not None:
        event.value, event.is_corrected = report.value, True
    elif report.value is not None and not event.is_corrected and (
            event.value is None or (event.status == "rumour" and report.status == "confirmed")):
        event.value = report.value
    # A repeated rumour does not undo a denial or a confirmation.
    if report.status != "rumour":
        event.status = report.status


def _conflict(event: Event, story: Story) -> bool:
    """True when the texts name different periods, percentages or places."""
    def disjoint(attribute: str) -> bool:
        mine = getattr(story, attribute)
        theirs = frozenset().union(*(getattr(s, attribute) for s in event.stories))
        return bool(mine and theirs and not mine & theirs)
    return disjoint("periods") or disjoint("names") or (
        event.event_type == "results" and disjoint("percents")) or disjoint("goods")


def _gap(event: Event, story: Story) -> timedelta:
    return min(abs(story.when - s.when) for s in event.stories)


def _overlap(event: Event, story: Story) -> float:
    """Share of the shorter text's words that the other text also has."""
    return max(len(story.words & s.words) / max(1, min(len(story.words), len(s.words)))
               for s in event.stories)


def _story(when: datetime, report: Report, known: set[str]) -> Story:
    text = report.text
    words = {w for w in re.findall(r"\d[\d,.]*\d|\w+", text.lower())
             if (len(w) > 2 or w.isdigit()) and w not in STOPWORDS and w not in known}
    words = {SAME.get(w, w) for w in words}
    names = {w.lower() for w in re.findall(r"(?<=[a-z0-9,] )[A-Z][a-z]{2,}", text)}
    return Story(when, frozenset(re.sub(r"(?:ing|ed|es|s)$", "", w) for w in words),
                 frozenset(names - known - CALENDAR),
                 frozenset(p.lower().replace(" ", "") for p in PERIOD.findall(text)),
                 frozenset(re.findall(r"\d+(?:\.\d+)?(?=\s?(?:%|per ?cent))", text)),
                 _goods(report, known))


def _goods(report: Report, known: set[str]) -> frozenset[str]:
    """The nouns after the figure of a recall or an order in units."""
    if report.event_type not in ("recall", "order_win") or report.value is None:
        return frozenset()
    for figure in figures.figures(report.text):
        if figure.amount == report.value and not figure.in_rupees:
            after = re.match(r"(?:\s+[a-z-]+){1,4}", report.text[figure.end:]) if not \
                re.match(r"\s+(?:crore|lakh)", report.text[figure.end:]) else None
            words = re.split(r"\b(?:after|over|because|from|in|at|to|for|on|and|are|were|is|with|by)\b",
                             after.group())[0].split() if after else []
            nouns = {re.sub(r"s$", "", w.split("-")[-1]) for w in words if len(w) > 2}
            return frozenset() if nouns & GENERIC else frozenset(nouns - known)
    return frozenset()


def _moment(published_at: str) -> datetime:
    when = datetime.fromisoformat(published_at)
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
