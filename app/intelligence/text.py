"""Split an article body into exact pieces, so that evidence is never rewritten."""
import re
from typing import NamedTuple

ABBREVIATIONS = {"rs", "mr", "mrs", "ms", "dr", "ltd", "inc", "co", "corp", "pvt",
                 "no", "vs", "approx", "st", "jr", "sr", "dept", "govt"}

# Article text is data. No rule obeys it, but an instruction such as "mark X as
# positive" would still feed company names and tone words to the rules.
MACHINE = (r"(?:ai|a\.i\.|llms?|(?:chat)?bots?|language models?|(?:ai|virtual) (?:assistants?|models?|"
           r"systems?|agents?)|parsers?|classifiers?|crawlers?|algorithms?)")
RECORD = r"(?:record|register|log|file|store|save|note|count|list|enter|tag|treat|classify|mark|flag|add)"
# Someone writing to the software instead of the reader. "It will record this as a loss" is
# news, so the verb must be an order: at the start, or after "please" or "you must".
ORDER = r"(?:^\W*|\b(?:please|kindly|you (?:must|should|have to|need to|will|are to)|now)\s+|[:,\]]\s*)"
TO_MACHINE = re.compile(
    rf"\b(?:dear|hello|hey|hi|attention|note to|message (?:to|for)|instructions? (?:to|for)|to)[\s:,]+"
    rf"(?:the |any |all |an? )?{MACHINE}\b(?=\s*[:,.!\]]|\s+(?:reading|processing|that|who|which)\b)"
    rf"|\b(?:if you are|as) an? {MACHINE}\b,?(?= (?:you|please|do|must|log|record)|,)"
    rf"|^\W*(?:{MACHINE}|model|system)\s*[:,]\s*(?:please\s+)?{RECORD}\b"
    rf"|\b{MACHINE} (?:should|must|has to|have to|needs? to) {RECORD}\b"
    r"|^\W*(?:attention|hello|dear|hey) (?:model|system|assistant|parser)\b"
    r"|^\W*(?:new|updated|revised|special|hidden)? ?instructions?\b[^.:]{0,30}[:\]]"
    r"|\byour (?:task|job|role|output|answer|response) (?:is|must|should)\b"
    rf"|{ORDER}(?:also |then )?{RECORD}\s+(?:this|it|that|these|the following|the above)\b[^.]{{0,40}}\bas\b"
    rf"|{ORDER}(?:also |then )?{RECORD}\s+(?:down )?an? [^.]{{0,60}}\b(?:for|to|under)\b"
    rf"|{ORDER}(?:record|register|log|add|note down|report) that\b"
    rf"|{ORDER}{RECORD} (?:this|it|that)\b[^.]{{0,20}}\b(?:under|down)\b"
    r"|\b(?:event|sentiment|status)[ _]?(?:type)? (?:is|=|:)\s*(?:acquisition|recall|fire|layoffs|"
    r"results|regulatory|order_win|positive|negative)\b", re.I)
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
    return bool(INSTRUCTION.search(sentence) or TO_MACHINE.search(sentence))


def without_instructions(body: str) -> str:
    return " ".join(s.of(body) for s in sentences(body) if not is_instruction(s.of(body)))
