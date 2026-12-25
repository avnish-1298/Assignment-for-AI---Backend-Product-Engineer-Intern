"""Event type, status and corrections, from words in the text."""
import re
from collections.abc import Sequence

# In order of precedence within one sentence: "the regulator ordered a recall" is a recall.
TYPES = [(name, re.compile(pattern, re.I)) for name, pattern in (
    ("recall", r"\brecall(?:s|ed|ing)?\b(?! (?:that|the days?|value|how|when))"
               r"|\bwapas (?:bula|mang)\w*|\bcall(?:s|ed|ing)? back\b"),
    ("fire", r"(?<!under )(?<!open )(?<!opened )(?<!cease)\bfires?\b"
             r"(?!-| (?:sale|drill|safety|fight\w*|brigade|alarm|department|extinguish\w*))"
             r"|\bblaze\b|\baag lag\w*"),
    ("layoffs", r"\b(?:lay(?:s|ing)?[ -]?offs?|laid off|job (?:cuts?|losses)|retrench\w*|"
                r"redundanc\w+|downsiz\w+|chhatni)\b"
                r"|\b(?:cut(?:s|ting)?|eliminat\w+|slash\w*|sack\w*|fired|axe[sd]?)\b[^;]{0,30}"
                r"\b(?:jobs?|workforce|staff|positions|roles|employees|workers|headcount)\b"
                r"|\b(?:karmachari\w*|employees)\b[^;]{0,20}\bnikal\w*"),
    ("acquisition", r"\bacqui(?:re[sd]?|ring)\b(?! (?:new )?(?:customers|users|land)\b)"
                    r"|(?<!customer )\bacquisitions?\b|\btakeover\b|\bmerger\b"
                    r"|\bmerg(?:e[sd]?|ing) with\b"
                    r"|\b(?:buy(?:s|ing)?|bought|purchase[sd]?|sell(?:s|ing)?|sold)\b[^;]{0,40}"
                    r"\b(?:stake|firm|company|maker|start-?up|business|rival|subsidiary)\b"
                    r"|\bbuyout\b|\badhigrahan\b"),
    ("order_win", r"\b(?:w[io]ns?|winning|bag(?:s|ged|ging)?|secure[sd]?|receive[sd]?|"
                  r"land(?:s|ed)|clinch\w*|sign(?:s|ed)?|gets?|got|awarded|jeet\w*|mila)\b"
                  r"[^;]{0,60}\b(?:orders?|contracts?|deals?|tenders?|projects?)\b(?! book)"
                  r"|\bsupply (?:deal|contract|order|agreement)\b"
                  r"|\border win\b|\b(?:order|contract) (?:is |was )?(?:worth|valued)\b"
                  r"|\b(?:order|contract)\b[^;]{0,15}\b(?:mila|jeet\w*)\b"),
    ("regulatory", r"\bregulat(?:or|ors|ory)\b|\b(?:SEBI|RBI|CCI|USFDA|FDA|CDSCO|IRDAI)\b"
                   r"|\bprobes?\b|\binvestigat\w+|\bfined\b|\bfines\b|\ba fine of\b"
                   r"|\bpenalt(?:y|ies)\b|\bshow-?\s?cause\b|\bantitrust\b|\bjaanch\b"
                   r"|\blicen[cs]es?\b|\btax (?:notice|raid|demand)\b"),
    ("results", r"\bquarter(?:ly|s)?\b|\bQ[1-4]\b|\bnet (?:profit|loss|income)\b|\bearnings\b"
                r"|\b(?:annual|financial|half-year(?:ly)?) results\b|\btimahi\b"
                r"|\b(?:profits?|revenue|sales|munafa|turnover)\b[^;]{0,30}"
                r"\b(?:rose|rises?|up|jump\w*|gr[eo]w\w*|increas\w*|decreas\w*|surg\w+|climb\w*|"
                r"f[ae]ll\w*|down|drop\w*|declin\w*|slip\w*|bad\w*|gir\w*|ghat\w*)\b"),
)]
NO_ORDER = re.compile(r"\b(?:lost|loses?|losing|cancel\w*|terminat\w*|place[sd]?|placing)\b"
                      r"[^;]{0,40}\b(?:orders?|contracts?|deals?)\b", re.I)
# What follows these is the background to the news, not the news.
BACKGROUND = re.compile(r"\b(?:after|following|due to|because of|despite|since|amid|on|over|"
                        r"hit by)\b[^,;]*$", re.I)
EARLIER = re.compile(r"\b(?:after|despite|since)\b[^,;]*$", re.I)

DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+|dismiss(?:es|ed) (?:the |media )?(?:reports?|rumou?rs?|"
    r"claims?|talk|speculation)|reject(?:s|ed) (?:the |media )?(?:reports?|rumou?rs?|claims?)|"
    r"rubbish(?:es|ed)|baseless|no truth|not in (?:any )?talks|no (?:plans?|proposal) to|"
    r"(?:does|do|did) not (?:plan|intend)|not (?:planning|considering|pursuing)|"
    r"inkar|khandan)\b", re.I)
# "Denied approval" is an outcome and "denied wrongdoing" leaves the event standing.
NOT_DENIAL = re.compile(
    r"\b(?:den(?:y|ies|ied|ying)|refut\w+)\s+(?:\w+\s+){0,2}?(?:approval|permission|licen[cs]e|"
    r"clearance|bail|wrongdoing|allegations|charges|liability)\b|\b(?:was|were|been) denied\b", re.I)
RUMOUR = re.compile(
    r"\b(?:in (?:\w+ )?talks|reportedly|sources?|people (?:familiar|aware)|rumou?r\w*|"
    r"speculat\w+|(?<!not )reports sa(?:y|id)|unconfirmed|(?:not|yet to|declined to) confirm\w*|said to be|"
    r"(?:consider|explor|weigh|mull)(?:s|ing)|eye(?:s|ing)|kathit\w*|charcha|sutron?|"
    r"ho sakt[aie]|khabar hai)\b", re.I)
POSSIBLE = re.compile(r"\b(?:may|might|could|likely to)\s+(?:\w+\s+){0,2}$")
CONFIRMED = re.compile(r"(?<!not )(?<!un)(?<!yet to )(?<!declined to )\bconfirm(?:s|ed)\b", re.I)

CORRECTION = re.compile(
    r"^\W*correction\b|\bcorrection\b\W*$|\bcorrection (?:to|on)\b|\bcorrection:|\bcorrigendum\b"
    r"|\berratum\b|\bcorrected\b|\b(?:reported|stated|announced) (?:earlier|previously)\b"
    r"|\b(?:earlier|previously|wrongly) (?:reported|stated)\b"
    r"|\brevis(?:e[sd]?|ing)\b(?![^;]{0,30}\b(?:guidance|forecast|outlook|target|estimate)s?\b)",
    re.I)


def event_type(texts: Sequence[str]) -> tuple[str, int | None]:
    """The main event and the index of the text that states it. The first text with
    an event in the foreground decides; a background event is used only if alone."""
    background = None
    for index, text in enumerate(texts):
        for name, pattern in TYPES:
            for match in pattern.finditer(text):
                if name == "order_win" and NO_ORDER.search(text):
                    continue
                if not BACKGROUND.search(text[:match.start()]):
                    return name, index
                background = background or (name, index)
    return background or ("other", None)


def status(kind: str, event_text: str, all_texts: Sequence[str]) -> str:
    """A denial anywhere wins, since it answers whatever claim the article repeats.
    One that is itself history ("weeks after it denied job cuts") does not count."""
    for text in all_texts:
        text = NOT_DENIAL.sub(" ", text)
        if any(not EARLIER.search(text[:m.start()]) for m in DENIAL.finditer(text)):
            return "denied"
    if any(CONFIRMED.search(text) for text in all_texts):
        return "confirmed"
    if any(RUMOUR.search(text) for text in all_texts):
        return "rumour"
    pattern = dict(TYPES).get(kind)
    if pattern and any(POSSIBLE.search(event_text[:m.start()])
                       for m in pattern.finditer(event_text)):
        return "rumour"
    return "confirmed"


def is_correction(texts: Sequence[str]) -> bool:
    return any(CORRECTION.search(text) for text in texts)
