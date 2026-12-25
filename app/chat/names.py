"""Find the companies a chat message means.

Chat is looser than news: case is unreliable and names are misspelt. In return the user
can be asked, so anything unclear is returned as candidates and never picked silently.
"""
import re
from collections.abc import Iterable
from typing import NamedTuple

from app.articles import Company
from app.chat.language import COMMON
from app.intelligence.companies import AFTER_NAME

ORDINALS = ({"first", "1", "1st", "former", "pehla", "pehli"},
            {"second", "2", "2nd", "latter", "doosra", "doosri"},
            {"third", "3", "3rd", "teesra", "teesri"})


class Found(NamedTuple):
    tickers: list[str]      # certain, in the order mentioned
    candidates: list[str]   # what an ambiguous or badly misspelt name may mean
    stranger: str | None    # a name such as "Falcon Airways" that is not Falcon Steel
    rest: str               # the message without the names


class Names:
    def __init__(self, companies: Iterable[Company]):
        self.companies = {c.ticker: c for c in companies}
        self._phrases: dict[tuple[str, ...], set[str]] = {}
        self._full: set[tuple[str, ...]] = set()
        for ticker, company in self.companies.items():
            words = _words(company.name)
            self._add(words, ticker, full=True)
            self._add((ticker.lower(),), ticker, full=True)
            for alias in company.aliases:
                self._add(_words(alias), ticker)
            # People shorten names even when the feed lists no alias.
            if words and len(words[0]) > 3 and words[0] not in COMMON:
                self._add(words[:1], ticker)
        self._longest = max(map(len, self._phrases), default=0)

    def _add(self, words: tuple[str, ...], ticker: str, full: bool = False) -> None:
        if words:
            self._phrases.setdefault(words, set()).add(ticker)
            if full:
                self._full.add(words)

    def find(self, text: str) -> Found:
        tokens = [(m.start(), m.end(), re.sub(r"'s?$", "", m.group().lower()))
                  for m in re.finditer(r"\w+(?:'s?)?", text)]
        tickers, candidates, stranger, near = [], [], None, set()
        rest, position, i = [], 0, 0
        while i < len(tokens):
            size, meant = self._at(text, tokens, i)
            if not meant:
                near |= self._near_miss(tokens[i][2])
                i += 1
                continue
            start, end = tokens[i][0], tokens[i + size - 1][1]
            other = self._other_company(text, tokens, i, size)
            if other:
                stranger = text[start:tokens[i + size][1]]
                end = tokens[i + size][1]
                size += 1
            elif len(meant) == 1:
                tickers += meant - set(tickers)
            else:
                candidates += sorted(meant - set(candidates))
            rest.append(text[position:start])
            position, i = end, i + size
        rest.append(text[position:])
        if not (tickers or candidates or stranger):
            candidates = sorted(near)
        return Found(tickers, [c for c in candidates if c not in tickers], stranger,
                     " ".join(" ".join(rest).split()))

    def _at(self, text: str, tokens: list, i: int) -> tuple[int, set[str]]:
        """The longest name starting at token i. An exact name beats a misspelt one of
        the same length, and a misspelt full name beats an exact short one."""
        words = [t[2] for t in tokens[i:i + self._longest]]
        for size in range(len(words), 0, -1):
            window = tuple(words[:size])
            if window in self._phrases:
                meant = self._phrases[window]
                if size == 1 and window[0] in COMMON and window in self._full \
                        and not text[tokens[i][0]:tokens[i][1]].isupper():
                    continue  # a ticker that is also an ordinary word
                extended = self._abbreviated(meant, words[1:2]) if size == 1 else None
                return (2, extended) if extended else (size, meant)
            meant = self._misspelt(window)
            if meant:
                return size, meant
        return 0, set()

    def _abbreviated(self, meant: set[str], following: list[str]) -> set[str] | None:
        """ "falcon ste": a short form of the next word of exactly one name."""
        if len(meant) < 2 or not following or len(following[0]) < 3:
            return None
        fits = {t for t in meant if len(_words(self.companies[t].name)) > 1
                and _words(self.companies[t].name)[1].startswith(following[0])}
        return fits if len(fits) == 1 else None

    def _misspelt(self, window: tuple[str, ...]) -> set[str]:
        if len(window) == 1 and (window[0] in COMMON or len(window[0]) < 4):
            return set()
        best, meant = None, set()
        for phrase, tickers in self._phrases.items():
            if len(window) == 1 and len(phrase) > 1:  # "falconsteel"
                pairs = [(window[0], "".join(phrase))]
            elif len(window) == len(phrase):
                pairs = list(zip(window, phrase))
            else:
                continue
            if phrase in self._full and len(phrase) == 1:
                continue  # a ticker one letter off is another ticker
            distances = [_distance(a, b, _allowed(b)) for a, b in pairs]
            if None in distances:
                continue
            total = sum(distances)
            if best is None or total < best:
                best, meant = total, set(tickers)
            elif total == best:
                meant |= tickers
        return meant

    def _near_miss(self, word: str) -> set[str]:
        """Too different to accept, close enough to ask "did you mean"."""
        if word in COMMON or len(word) < 6:
            return set()
        return {ticker for phrase, tickers in self._phrases.items()
                if len(phrase) == 1 and len(phrase[0]) >= 6
                and (word[:4] == phrase[0][:4] or word[-4:] == phrase[0][-4:])
                and _distance(word, phrase[0], _allowed(phrase[0]) + 1) is not None
                for ticker in tickers}

    def _other_company(self, text: str, tokens: list, i: int, size: int) -> bool:
        """ "Falcon Airways": a short name followed by a capitalised unknown word."""
        window = tuple(t[2] for t in tokens[i:i + size])
        if size != 1 or window in self._full or i + 1 >= len(tokens):
            return False
        start, end, word = tokens[i + 1]
        return (text[tokens[i][1]:start].isspace() and text[start].isupper()
                and text[start + 1:end].islower() and word not in COMMON | AFTER_NAME
                and not text.istitle())

    def choose(self, text: str, candidates: list[str]) -> list[str]:
        """Read an answer to "which one?": "the bank", "second", "both"."""
        words = set(_words(text))
        if words & {"both", "dono"} and len(candidates) == 2:
            return candidates
        for ordinal, ticker in zip(ORDINALS, candidates):
            if words & ordinal:
                return [ticker]
        parts = {t: set(_words(self.companies[t].name)) for t in candidates if t in self.companies}
        shared = set.intersection(*parts.values()) if parts else set()
        chosen = [t for t, own in parts.items()
                  if any(_same_word(w, o) for w in words for o in own - shared)]
        return chosen if len(chosen) == 1 else []


def _words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", text.lower()))


def _same_word(word: str, target: str) -> bool:
    return len(word) > 2 and (target.startswith(word)
                              or _distance(word, target, _allowed(target)) is not None)


def _allowed(word: str) -> int:
    """Typing errors accepted for a word of this length."""
    return 0 if len(word) < 4 else 1 if len(word) < 8 else 2


def _distance(a: str, b: str, limit: int) -> int | None:
    """Edits between two words, a swap of neighbours counting once; None over limit."""
    if abs(len(a) - len(b)) > limit:
        return None
    before, last = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, before[j - 2] + 1)
            row.append(cost)
        before, last = last, row
    return last[-1] if last[-1] <= limit else None
