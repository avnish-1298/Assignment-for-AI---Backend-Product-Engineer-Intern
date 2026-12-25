"""Tone of a text for one company: a word list, plus metrics that move up or down."""
import re

GOOD_METRIC = (r"profits?|revenues?|sales|income|margins?|earnings|ebitda|turnover|shares?|"
               r"stock|demand|orders?|exports?|volumes?|prices|output|munafa|bikri|kamai")
BAD_METRIC = (r"loss(?:es)?|costs?|expenses?|debts?|npas?|loans?|complaints?|defects?|"
              r"nuksan|kharch\w*")
UP = (r"rose|ris(?:e|es|en|ing)|up|jump\w*|gr[eo]w\w*|climb\w*|surg\w+|increas\w*|gain\w*|"
      r"higher|doubl\w+|tripl\w+|soar\w*|improv\w*|widen\w*|high|badh\w*|uchha?l\w*|record")
DOWN = (r"f[ae]ll(?:s|en|ing)?|down|drop\w*|declin\w*|slip\w*|decreas\w*|lower|low|tumbl\w*|"
        r"halv(?:ed|es)|sank|sink\w*|dip(?:s|ped)?|weaken\w*|crash\w*|shr[aiu]nk\w*|narrow\w*|slump\w*|plung\w*|plummet\w*|slid\w*|gir\w*|ghat\w*")
GOOD = (r"strong\w*|robust|healthy|boost\w*|growth|upgrad\w+|beat(?:s|ing)?|approv(?:al|ed|es)|"
        r"clearance|cleared|breakthrough|expan(?:d|ds|ded|sion)|milestone|mazboot\w*|behtar\w*|"
        r"manzoori|profitable|praised?|award(?:s|ed)?|w[io]ns?")
BAD = (r"weak\w*|kamzor\w*|loss(?:es)?|probes?|investigat\w+|lawsuits?|sued?|blow|setback|"
       r"penalt(?:y|ies)|fine[ds]|fraud\w*|mislead\w*|overheat\w*|defect\w*|fault\w*|faulty|"
       r"scrutiny|inquir(?:y|ies)|enquir(?:y|ies)|raid(?:s|ed)|accidents?|injur\w+|kill\w*|deaths?|halt\w*|stopped|shutdown|shut|downgrad\w+|default\w*|"
       r"strikes?|miss(?:es|ed)|lost|loses|cancel\w*|damag\w+|scandal|violat\w+|banned|ban|"
       r"suspend\w*|show-?\s?cause|warn(?:s|ed|ing)|allegations?|nuksan|kharab|girawat|"
       r"delay(?:s|ed)?|concerns?|crisis|resign(?:s|ed)|boycott\w*|refused|revoked")
NEGATION = {"no", "not", "never", "without", "nahi", "nahin", "neither", "nor", "denied"}
PENDING = {"seek", "seeks", "seeking", "await", "awaits", "awaiting", "pending", "applied",
           "applies", "denied", "refused", "rejected", "without", "waiting"}
# After these comes background, which explains the news and is not a second piece of news.
CAUSE = re.compile(
    r"\b(?:because of|due to|owing to|on account of|amid|thanks to|despite|in spite of)\b.*", re.I | re.S)

# "Closed its inquiry" and "cut accidents" are good news although they name something bad.
RESOLVED = re.compile(
    r"\b(?:clos(?:es|ed)|drop(?:s|ped)|end(?:s|ed)|dismiss(?:es|ed)|quash(?:es|ed)|withdrew|"
    r"overturn(?:s|ed)|cleared of|cut(?:s)?|reduc(?:es|ed)|fewer)\s+(?:\w+\s+){0,3}?"
    r"(?:(?:inquir|enquir|investigat|allegation|probe|lawsuit|case|penalt|fine|ban|charge|accident|"
    r"damage|defect|injur|death|delay)\w*(?:\s+and\s+)?)+", re.I)
PREVENTED = re.compile(r"\b(?:avoid\w*|prevent\w*|against|fight\w*)\s+(?:\w+\s+)?\w+|"
                       r"\b\w+\s+(?:prevention|insurance|protection)\b", re.I)
GO_AHEAD = re.compile(r"\bgreen light\b|\bgo-?ahead\b(?<!to go ahead)|\bthe nod\b", re.I)
# "Ghata" is a noun (a loss) here, and a verb (fell) in "munafa ghata".
LOSS_NOUN = re.compile(r"\bghaat[ae]\b|(?<=\bka )ghata\b|(?<=\bke )ghate\b|(?<=\bbhari )ghata\b"
                       r"|(?<!munafa )(?<!bikri )(?<!kamai )(?<!% )\bghat[ae]\b"
                       r"(?= (?:hua|hui|uth\w*|jhel\w*|badh\w*|kam|mein|me)\b)", re.I)
LESS = re.compile(r"\bkam (?:hua|hui|ho\w*)\b", re.I)

BAD_PHRASE = re.compile(r"\b(?:in the red|under fire|a fine|in trouble|red flags?)\b", re.I)

WORD = re.compile(r"[\w'-]+")
CLAUSE = re.compile(r"[,;:]|\b(?:but|while|whereas|however|although|though|and|par|lekin)\b",
                    re.I)

# What an event says about the company when it really happened.
BASE = {"recall": -1, "layoffs": -1, "fire": -1, "order_win": 1}


def tone(text: str) -> set[int]:
    """Which of +1 and -1 the text expresses; both when it is mixed."""
    text = GO_AHEAD.sub("clearance", LESS.sub("gira", LOSS_NOUN.sub("nuksan", text)))
    good = {1} if RESOLVED.search(text) else set()
    text = PREVENTED.sub(" ", RESOLVED.sub(" ", text))
    main = CAUSE.sub("", text)
    found = _tone(main)
    if not found and main != text:  # the background is the only thing with a tone
        found = _tone(text)
    return found | good | ({-1} if BAD_PHRASE.search(text) else set())


def _tone(text: str) -> set[int]:
    found, metric = set(), None
    for clause in CLAUSE.split(text):
        scores, metric = _clause_tone(clause, metric)
        found |= scores
    return found


def _clause_tone(clause: str, earlier: str | None) -> tuple[set[int], str | None]:
    """`earlier` is the metric of the clause before: "net profit of 5 crore, up 14%"."""
    words = [word.lower() for word in WORD.findall(clause)]
    found, used = set(), set()
    metrics = [word for word in words if _is(f"{GOOD_METRIC}|{BAD_METRIC}", word)]
    for i, word in enumerate(words):
        direction = 1 if _is(UP, word) else -1 if _is(DOWN, word) else 0
        if not direction:
            continue
        metric = _nearest_metric(words, i)
        if metric is not None:
            used |= {i, metric}
            if not _negated(words, i):
                found.add(direction * (-1 if _is(BAD_METRIC, words[metric]) else 1))
        elif i == 0 and earlier and words[1:2] != ["to"]:  # not "up to 14%"
            found.add(direction * (-1 if _is(BAD_METRIC, earlier) else 1))
    for i, word in enumerate(words):
        score = 1 if _is(GOOD, word) else -1 if _is(BAD, word) else 0
        if not score or i in used or _negated(words, i):
            continue
        if word.startswith(("approv", "clearance")) and PENDING & set(words[max(0, i - 5):i]):
            if {"denied", "refused", "rejected"} & set(words[max(0, i - 5):i]):
                found.add(-1)
            continue
        found.add(score)
    return found, metrics[-1] if metrics else earlier


def _nearest_metric(words: list[str], i: int) -> int | None:
    """The metric a direction word describes: "profit fell", or "higher costs"."""
    before = [j for j in range(max(0, i - 5), i) if _is(f"{GOOD_METRIC}|{BAD_METRIC}", words[j])]
    after = [j for j in range(i + 1, min(len(words), i + 4))
             if _is(f"{GOOD_METRIC}|{BAD_METRIC}", words[j])]
    if after and (words[i] in {"higher", "lower", "rising", "falling", "record", "low", "high"}
                  or not before):
        return after[0]
    return before[-1] if before else None


def _negated(words: list[str], i: int) -> bool:
    return bool(NEGATION & set(words[max(0, i - 3):i])
                or {"nahi", "nahin"} & set(words[i + 1:i + 3]))


def _is(pattern: str, word: str) -> bool:
    return re.fullmatch(pattern, word) is not None


def label(scores: set[int]) -> str:
    return {(): "neutral", (1,): "positive", (-1,): "negative"}.get(tuple(scores), "mixed")
