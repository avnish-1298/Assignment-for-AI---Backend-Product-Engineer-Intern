"""A small classifier for wording the rules do not know: naive Bayes over pieces of words.

It learns from training/articles.txt when it is first used, which takes a fraction of a
second. Pieces of three to five letters ("burn", "layo") let it relate forms and spellings
it has not seen. The rules stay first, because they can be read and corrected one by one;
this only answers where they find nothing.
"""
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cache
from pathlib import Path

TRAINING = Path(__file__).parent / "training" / "articles.txt"
SMOOTHING = 0.1  # added to every count, so that an unseen piece does not rule a label out

# Below this share of familiar pieces a text is too unlike the training sentences to judge.
# In cross-validation it costs 4 of 568 answers, and it halves the guesses on real headlines
# about politics or share tips.
FAMILIAR = 0.7


def pieces(text: str) -> set[str]:
    """Every run of 3 to 5 characters within a word; a space marks its start and end."""
    # Names and digits say nothing about the kind of news. "Qqqq" stands for a hidden name.
    text = re.sub(r"\bthe company\b|\bQq+(?:['’]s)?|\d[\d,.]*", " ", text)
    return {word[i:i + size] for word in (f" {w} " for w in re.findall(r"\w+", text.lower()))
            for size in (3, 4, 5) for i in range(len(word) - size + 1)}


class NaiveBayes:
    def __init__(self, examples: Iterable[tuple[str, str]]):
        """Examples are (label, text)."""
        counts: dict[str, Counter] = defaultdict(Counter)
        texts: Counter = Counter()
        for label, text in examples:
            counts[label].update(pieces(text))
            texts[label] += 1
        self._known = set().union(*counts.values())
        self._prior = {label: math.log(n / texts.total()) for label, n in texts.items()}
        self._weights, self._unseen = {}, {}
        for label, found in counts.items():
            total = math.log(found.total() + SMOOTHING * len(self._known))
            self._weights[label] = {p: math.log(n + SMOOTHING) - total for p, n in found.items()}
            self._unseen[label] = math.log(SMOOTHING) - total

    def scores(self, text: str) -> dict[str, float]:
        """Log probability of each label, up to a constant. Pieces never met are skipped."""
        known = pieces(text) & self._known
        return {label: prior + sum(self._weights[label].get(p, self._unseen[label]) for p in known)
                for label, prior in self._prior.items()}

    def best(self, text: str, default: str) -> tuple[str, float]:
        """The likeliest label, and how far it leads `default` in log probability."""
        found = pieces(text)
        if len(found & self._known) < FAMILIAR * len(found):
            return default, 0.0
        scores = self.scores(text)
        label = max(scores, key=scores.get)
        return label, scores[label] - scores[default]


def examples(path: Path = TRAINING) -> list[list[str]]:
    """Rows of event type, tone and sentence."""
    return [line.split("|", 2) for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")]


@cache
def kinds() -> NaiveBayes:
    return NaiveBayes((kind, text) for kind, _, text in examples())


@cache
def tones() -> NaiveBayes:
    return NaiveBayes((tone, text) for _, tone, text in examples())
