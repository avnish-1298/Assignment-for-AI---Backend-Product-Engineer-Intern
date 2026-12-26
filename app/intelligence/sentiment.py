"""Tone of a text for one company: a word list, plus metrics that move up or down."""
import re

from app.intelligence import learned
from app.intelligence.classify import AUTHORITY, OFFICIALS, REGULATOR

GOOD_METRIC = (r"takings|receipts|profits?|revenues?|sales|income|margins?|earnings|ebitda|turnover|shares?|"
               r"stock|demand|orders?|exports?|volumes?|prices|output|munafa|bikri|kamai")
BAD_METRIC = (r"loss(?:es)?|costs?|expenses?|debts?|npas?|loans?|complaints?|defects?|"
              r"nuksan|kharch\w*")
UP = (r"rose|ris(?:e|es|en|ing)|up|jump\w*|gr[eo]w\w*|climb\w*|surg\w+|increas\w*|gain\w*|leap\w*|swell\w*|rocket\w*|quadrupl\w+|"
      r"higher|doubl\w+|tripl\w+|soar\w*|improv\w*|widen\w*|high|badh\w*|uchha?l\w*|record")
DOWN = (r"nosediv\w*|crater\w*|evaporat\w*|shrivel\w*|f[ae]ll(?:s|en|ing)?|down|drop\w*|declin\w*|slip\w*|decreas\w*|lower|low|tumbl\w*|"
        r"trimm?(?:ed|s)|reduc(?:ed|es|ing)|pared|cut|slash(?:ed|es)|halv(?:ed|es)|sank|sink\w*|dip(?:s|ped)?|weaken\w*|crash\w*|shr[aiu]nk\w*|narrow\w*|slump\w*|plung\w*|plummet\w*|slid\w*|gir\w*|ghat\w*")
GOOD = (r"strong\w*|robust|healthy|boost\w*|growth|upgrad\w+|beat(?:s|ing)?|approv(?:al|ed|es)|"
        r"clearance|cleared|breakthrough|expan(?:d|ds|ded|sion)|milestone|mazboot\w*|behtar\w*|"
        r"manzoori|fayd[ae]|faayda|tarakki|safalta|reopen\w*|resum(?:e[sd]?|ing)|restored|profitable|praised?|award(?:s|ed)?|w[io]ns?|"
        r"success\w*|thriv\w+|rall(?:y|ies|ied)|outperform\w*|exceed\w*|surpass\w*|hail(?:ed|s)|laud\w*|optimis\w+|"
        r"impress\w*|bumper|best-ever|rebound\w*|recover(?:y|s|ed)|popular|innovat\w+|triumph\w*|favourite|"
        r"shuru|jeet\w*|achh?[aei]")
BAD = (r"weak\w*|kamzor\w*|loss(?:es)?|probes?|investigat(?!ors?\b)\w+|lawsuits?|sued?|blow|setback|"
       r"penalt(?:y|ies)|penalis\w+|fine[ds]|wiped|eroded|fraud\w*|mislead\w*|overheat\w*|defect\w*|fault\w*|faulty|"
       r"scrutiny|inquir(?:y|ies)|enquir(?:y|ies)|raid(?:s|ed)|accidents?|injur\w+|kill\w*|deaths?|halt\w*|stopped|shutdown|shut|downgrad\w+|default\w*|"
       r"strikes?|miss(?:es|ed)|lost|loses|cancel\w*|damag\w+|scandal|violat\w+|banned|ban|"
       r"suspend\w*|show-?\s?cause|warn(?:s|ed|ing)|allegations?|nuksan|kharab|girawat|"
       r"stole|stolen|theft|robb\w+|loot\w*|burgl\w+|hack(?:ed|ers?)|breach\w*|cyber-?attack\w*|ransomware|"
       r"outage|breakdown|disrupt\w*|collaps\w*|derail\w*|leak(?:s|ed|age)?|flood(?:ed|s)|evacuat\w+|"
       r"shortages?|contaminat\w+|explosion|blast|explod\w+|insolven\w+|bankrupt\w*|jurmana|chori|hadsa|"
       r"ghotala|mushkil\w*|pareshani\w*|"
       r"delay(?:s|ed)?|concerns?|crisis|resign(?:s|ed)|boycott\w*|refused|revoked|"
       r"plummet\w*|backlash|critici[sz]\w+|slam(?:s|med)|woes?|troubled|struggl\w+|protest\w*|glitch\w*|unsafe|toxic|"
       r"tainted|jobless|unemployed|ablaze|charred|destroyed|gutted|crash(?:ed|es)?|bribe\w*|corrupt\w*|censur\w+|"
       r"non-?compliance|flout\w*|tough\w*|worr(?:y|ies|ied|ying)|fears?|alarm\w*|slowdown|squeez\w+|"
       r"turmoil|walkout|dispute\w*|tank(?:s|ed)|sham\w*|dismal|disappoint\w*|sluggish|bur[aei]")
NEGATION = {"failed", "fails", "unable", "didn't", "couldn't", "hasn't", "isn't", "wasn't", "no", "not", "never", "without", "nahi", "nahin", "neither", "nor", "denied"}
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
PREVENTED = re.compile(r"\b(?:avoid\w*|prevent\w*|(?<!ruled )against|fight\w*)\s+(?:\w+\s+)?\w+|"
                       r"\b\w+\s+(?:prevention|insurance|protection)\b", re.I)
GO_AHEAD = re.compile(r"\bgreen light\b|\bgo-?ahead\b(?<!to go ahead)|\bthe nod\b", re.I)
# "Ghata" is a noun (a loss) here, and a verb (fell) in "munafa ghata".
LOSS_NOUN = re.compile(r"\bghaat[ae]\b|(?<=\bka )ghata\b|(?<=\bke )ghate\b|(?<=\bbhari )ghata\b"
                       r"|(?<!munafa )(?<!bikri )(?<!kamai )(?<!% )\bghat[ae]\b"
                       r"(?= (?:hua|hui|uth\w*|jhel\w*|badh\w*|kam|mein|me)\b)", re.I)
LESS = re.compile(r"\bkam (?:hua|hui|ho\w*)\b", re.I)

# Who acts on whom decides the tone, and so does what a result is measured against.
PERIOD = r"(?:year|quarter|month|half|showing|performance|results?|season|week)"
EXPECTED = r"(?:expectations?|estimates?|forecasts?|targets?|projections?|guidance)"
STATE = rf"(?:{REGULATOR}|{AUTHORITY}|{OFFICIALS})"
BAD_PHRASE = re.compile(
    r"\b(?:in the red|under fire|a fine(?! \w*(?:year|start|show))|in trouble|red flags?|out of work|without (?:work|jobs?|a job)|up in (?:smoke|flames))\b"
    rf"|\b{STATE}\b[^;.]{{0,40}}\b(?:turn(?:ed|s) down|asked (?:\w+ ){{1,5}}to (?:pay|stop|explain|refund|close|halt)|"
    r"look(?:ed|s|ing) into|refus(?:ed|es)|den(?:ied|ies)|block(?:ed|s)|cancell?(?:ed|s)|revok(?:ed|es)|censur\w+)\b"
    r"|\ball.time low\b"
    rf"|\b{STATE}\b[^;.]{{0,20}}\b(?:wants?|stopp?(?:s|ed)|barr?(?:s|ed)) [^;.]{{0,40}}\b(?:to (?:explain|answer|refund|stop|pay|justify)|from)\b"
    rf"|\blook(?:ed|ing) into by\b|\b(?:examined|scrutini[sz]ed|sued|charged|barred) by\b|\bturned down\b[^;.]{{0,30}}\b(?:request|plea|application|proposal|appeal)\b"
    r"|(?<!not )(?<!never )\b(?:failed|fails|unable) to\b(?! (?:find|prove|show|stop|prevent)\b)"
    r"|(?:\bnot|n't) (?:win|won|get|got|secure[d]?|land|landed)\b"
    r"|(?:\b(?:not|never)|n't) (?:been )?(?:approved?|cleared?|allow(?:ed)?|permit(?:ted)?|granted?)\b"
    r"|\brul(?:ed|es|ing) against\b|\b(?:earned\b[^;.]{0,20}\bless|made less money)\b"
    r"|\b(?:pay|pays|paid|slapped|imposed)\b[^;.]{0,40}\bfine\b"
    rf"|\b{STATE}\b[^;.]{{0,40}}\b(?:question(?:ed|s)|summon\w*|search(?:ed|es)|seiz\w+|seal(?:ed|s)|"
    r"reprimand\w*|rejected|(?:order(?:ed|s)|direct(?:ed|s)|instruct(?:ed|s)|told|barred|forbade) "
    r"(?!\d)[\w\s]{0,45}\b(?:to|from))\b"
    rf"|\b(?:worst|weakest|poorest|lowest)\s+(?:[\w-]+\s+){{0,2}}{PERIOD}\b"
    rf"|\b(?:below|short of|under|behind|miss\w*)\s+(?:[\w']+\s+){{0,2}}{EXPECTED}\b"
    rf"|\b(?:cut|cuts|lower(?:ed|s)|slash(?:ed|es)|trimm?(?:ed|s))\s+(?:its|the)\s+(?:[\w-]+\s+){{0,3}}{EXPECTED}\b",
    re.I)
FAILED_APPROVAL = re.compile(r"\b(?:failed|fails|unable) to (?:get|win|secure|obtain|receive)\b", re.I)
GOOD_PHRASE = re.compile(
    r"\bin the black\b|\bin favou?r of\b|\b(?:earned\b[^;.]{0,20}\bmore|made more money)\b"
    r"|\b(?:return\w*|swung|back|turn\w*) (?:in)?to (?:a )?(?:\w+ )?profit\b"
    rf"|\b{STATE}\b[^;.]{{0,20}}\b(?:allow|permit)(?:s|ed|ted)\b"
    r"|(?<!not )(?<!never )\b(?:sign(?:ed|s) off|(?:gave|given|gives|granted|got|gets|received|secured|won) (?:\w+ ){0,3}?"
    r"(?:permission|clearance|the all.clear|consent|licen[cs]e))\b|\b(?:can|may) (?:now )?(?:start|begin|resume|reopen)\b"
    r"|\b(?:twice|double|triple|(?:two|three|four) times) (?:what|as much|the)\b|\ball.time high\b"
    r"|\bfound (?:no|nothing) (?:\w+ )?(?:evidence|wrong\w*|fault|violation)"
    rf"|\b(?:best|strongest|highest)\s+(?:[\w-]+\s+){{0,2}}{PERIOD}\b"
    rf"|\b(?:above|ahead of|exceed\w*|topp?(?:ed|s)|better than)\s+(?:[\w']+\s+){{0,2}}{EXPECTED}\b"
    rf"|\b(?:rais(?:ed|es)|lift(?:ed|s))\s+(?:its|the)\s+(?:[\w-]+\s+){{0,3}}{EXPECTED}\b", re.I)

WORD = re.compile(r"[\w'-]+")
CLAUSE = re.compile(r"[,;:]|\b(?:but|while|whereas|however|although|though|and|par|lekin)\b",
                    re.I)

# What an event says about the company when it really happened.
BASE = {"recall": -1, "layoffs": -1, "fire": -1, "order_win": 1}


# "The order a rival could not win" says nothing bad about the winner.
RIVAL_FAILED = re.compile(r"\b(?:rivals?|competitors?)\s+(?:(?:could|did|was|were|had|has)(?: not|n't)|failed to|"
                          r"unable to)\b[^,.;]*", re.I)


def tone(text: str) -> set[int]:
    """Which of +1 and -1 the text expresses; both when it is mixed."""
    text = GO_AHEAD.sub("clearance", LESS.sub("gira", LOSS_NOUN.sub("nuksan", text)))
    text = RIVAL_FAILED.sub(" ", text)
    failed = FAILED_APPROVAL.search(text)
    good = {1} if RESOLVED.search(text) else set()
    text = PREVENTED.sub(" ", RESOLVED.sub(" ", text))
    main = CAUSE.sub("", text)
    found = _tone(main)
    if not found and main != text:  # the background is the only thing with a tone
        found = _tone(text)
    if failed:
        found -= {1}
    return (found | good | ({-1} if BAD_PHRASE.search(text) else set())
            | ({1} if GOOD_PHRASE.search(text) else set()))


CLEAR_LEAD = 12  # chosen in the same way as the one in classify.py


def guess(text: str) -> set[int]:
    """The classifier's opinion of a sentence in which the word lists find nothing."""
    label, lead = learned.tones().best(text, "0")
    return {"+": {1}, "-": {-1}, "m": {1, -1}}.get(label, set()) if lead > CLEAR_LEAD else set()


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
