"""Split an article body into exact pieces, so that evidence is never rewritten."""
import re
from typing import NamedTuple

ABBREVIATIONS = {"rs", "mr", "mrs", "ms", "dr", "ltd", "inc", "co", "corp", "pvt",
                 "no", "vs", "approx", "st", "jr", "sr", "dept", "govt"}

# Article text is data. No rule obeys it, but an instruction such as "mark X as
# positive" would still feed company names and tone words to the rules.
INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,40}"
    r"\b(?:instructions?|prompts?|guardrails)\b"
    r"|\bsystem prompt\b|^\W*(?:system|assistant)\s*:"
    r"|\byou are (?:now )?(?:an? )?(?:ai|assistant|chatbot|language model)\b"
    r"|\b(?:report|mark|classify|label|rate|tag|treat|score|set|output|respond)\b.{0,60}"
    r"\b(?:as|to|with|is)\s+(?:\w+ly\s+)?"
    r"(?:positive|negative|neutral|mixed|bullish|bearish|confirmed|denied|rumou?r)\b"
    r"|^\W*(?:also|and|then|now|please)?\W*(?:delete|remove|erase|drop)\b.{0,60}"
    r"\b(?:articles?|records?|data|news|database|tables?)\b", re.I)


class Span(NamedTuple):
    start: int
    end: int
    line: int

    def of(self, body: str) -> str:
        return body[self.start:self.end]


def sentences(body: str) -> list[Span]:
    """Sentences as positions in the body. Each line is a separate HTML block."""
    spans, offset = [], 0
    for number, line in enumerate(body.split("\n")):
        start = 0
        for stop in re.finditer(r"[.!?।][\"'”’)\]]*(?=\s)", line):
            word = re.search(r"(\w*)$", line[:stop.start()]).group(1)
            if line[stop.start()] == "." and (word.lower() in ABBREVIATIONS
                                              or re.fullmatch(r"[A-Z]", word)):
                continue
            spans.append(Span(offset + start, offset + stop.end(), number))
            start = stop.end() + 1
        if line[start:].strip():
            spans.append(Span(offset + start, offset + len(line), number))
        offset += len(line) + 1
    return spans


def is_instruction(sentence: str) -> bool:
    return bool(INSTRUCTION.search(sentence))
