"""Find which companies a text names. An uncertain match is reported, not guessed."""
import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from app.articles import Company

# An alias can be an ordinary word ("Falcon"), so alone it only counts next to one of these.
BUSINESS = re.compile(
    r"\b(?:shares?|stocks?|investors?|profits?|revenue|sales|earnings|results|quarter\w*|"
    r"crores?|lakhs?|orders?|contracts?|deals?|clients?|customers?|company|firm|ceo|cfo|"
    r"chairman|board|management|plants?|factory|factories|recall\w*|acqui\w+|merger|"
    r"takeover|stake|regulat\w+|probe|fined|penalty|lawsuit|layoffs?|laid off|lay off|"
    r"employees|workers|staff|launch\w*|brand|dealers?|munafa|karobar|wapas|"
    r"karmachari\w*)\b", re.I)
# After an alias, a capitalised word outside this list suggests a different company.
AFTER_NAME = {"shares", "stock", "group", "limited", "ltd", "inc", "chief", "chairman",
              "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
# "Falcon's hotel" is the company's; "a falcon's nest" and "Maria Falcon's shop" are not.
PREMISES = re.compile(
    r"['’]s\s+((?:[\w-]+\s+){0,2}?)(?:hotels?|kitchen|shops?|stores?|offices?|warehouses?|mills?|godowns?|"
    r"depots?|showrooms?|studios?|branch(?:es)?|outlets?|headquarters|premises|site|building|laborator(?:y|ies)|"
    r"lab|labs|fleet|website|app)\b")
PERSON = re.compile(r"\b(?!(?:The|A|An|At|In|On|From|For|But|And|To|Of|By|After|When)\s)[A-Z][a-z]+\s+$")
ASIDE = re.compile(r"\b(?:unlike|than|like|compared (?:to|with))\s+$", re.I)


class Match(NamedTuple):
    start: int
    end: int
    tickers: frozenset[str]
    is_alias: bool


class Names(NamedTuple):
    """Companies named in one sentence. `unclear` means a name was seen that could
    not be resolved, so the sentence must not be credited to another company."""
    found: list[tuple[int, int, str]]
    unclear: bool


class CompanyIndex:
    def __init__(self, companies: Iterable[Company]):
        companies = list(companies)
        self._names: dict[str, set[str]] = {}
        self._tickers = {c.ticker for c in companies}
        self._aliases: dict[str, set[str]] = {}
        for company in companies:
            self._names.setdefault(_key(company.name), set()).add(company.ticker)
            for alias in company.aliases:
                self._aliases.setdefault(_key(alias), set()).add(company.ticker)
        # An alias registered for one company but starting another's name is ambiguous.
        for alias, tickers in self._aliases.items():
            for name, owners in self._names.items():
                if name.startswith(alias + " "):
                    tickers |= owners
        phrases = {*self._names, *self._aliases, *map(_key, self._tickers)} - {""}
        # Longest first, so "Falcon Steel" is never read as the alias "Falcon".
        pattern = "|".join(re.escape(p).replace(r"\ ", r"[\s-]+")
                           for p in sorted(phrases, key=len, reverse=True))
        self._pattern = re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.I) if phrases else None

    def matches(self, text: str) -> list[Match]:
        """Every known name in the text, ignoring case, with all companies it may mean."""
        found = []
        for match in self._pattern.finditer(text) if self._pattern else ():
            key = _key(match.group())
            if key in self._names:
                tickers, is_alias = self._names[key], False
            elif match.group() in self._tickers:  # exact case: a ticker may be a word
                tickers, is_alias = {match.group()}, False
            elif key in self._aliases:
                tickers, is_alias = self._aliases[key], True
            else:
                continue
            found.append(Match(match.start(), match.end(), frozenset(tickers), is_alias))
        return found

    def resolve(self, texts: Sequence[str]) -> list[Names]:
        """Name the companies in each text, treating the texts as one article."""
        matched = [self.matches(text) for text in texts]
        certain = {t for matches in matched for m in matches
                   if not m.is_alias and len(m.tickers) == 1 for t in m.tickers}
        result = []
        for text, matches in zip(texts, matched):
            found, unclear = [], False
            for match in matches:
                if ASIDE.search(text[:match.start]):
                    unclear = True
                    continue
                ticker = _choose(text, match, certain) or _owner(text, match, texts)
                if ticker:
                    found.append((match.start, match.end, ticker))
                else:
                    unclear = True
            result.append(Names(found, unclear))
        return result


def _key(name: str) -> str:
    return " ".join(re.split(r"[\s-]+", name.strip())).lower()


def _owner(text: str, match: Match, texts: Sequence[str]) -> str | None:
    """The company in "Falcon's Pune hotel". A capitalised word in between may be part of
    another name ("Falcon's Nest hotel"), so it must also occur without the name."""
    owned = PREMISES.match(text[match.end:])
    if not (owned and match.is_alias and len(match.tickers) == 1 and match.end > match.start
            and text[match.start].isupper()) or PERSON.search(text[:match.start]):
        return None
    alias = re.escape(text[match.start:match.end])
    for word in re.findall(r"\b[A-Z][\w-]*", owned[1]):
        if not any(re.search(rf"(?<!{alias}['’]s )\b{word}\b", t) for t in texts):
            return None
    return next(iter(match.tickers))


def _choose(text: str, match: Match, certain: set[str]) -> str | None:
    if not match.is_alias:
        return next(iter(match.tickers)) if len(match.tickers) == 1 else None
    word = text[match.start:match.end]
    if word.islower() and not text.islower():
        return None  # an ordinary word in normal prose: "a falcon was seen"
    following = re.match(r"\s+([A-Z][a-z]+)", text[match.end:])
    is_title = sum(w[0].isupper() for w in re.findall(r"[A-Za-z]{4,}", text)) > 3
    if following and not is_title and following.group(1).lower() not in AFTER_NAME:
        return None  # "Falcon Airways" is not Falcon Steel
    named = match.tickers & certain
    if len(named) == 1:
        return next(iter(named))  # the article spells out which one it means
    if len(match.tickers) == 1 and BUSINESS.search(text):
        return next(iter(match.tickers))
    return None
