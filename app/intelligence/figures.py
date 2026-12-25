"""Read an event's main number: crore for money, otherwise units or people."""
import re
from collections.abc import Sequence
from typing import NamedTuple

NUMBER = re.compile(
    r"(?<![\w.,/–-])(?P<currency>₹\s*|(?:rs\.?|inr|rupees)\s*)?"
    r"(?P<number>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>lakh crore|crores?|cr|lakhs?|lacs?|million|mn|billion|bn|thousand|k)\b)?"
    r"(?!\w|[.,/]\d)", re.I)
SCALES = {"lakh crore": 1e12, "crore": 1e7, "cr": 1e7, "lakh": 1e5, "lac": 1e5,
          "million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}
RUPEE_SCALES = {"lakh crore", "crore", "cr", "lakh", "lac"}

PEOPLE = (r"(?:employees|workers|staff\w*|jobs?|people|persons|positions|roles|engineers|"
          r"personnel|karmachari\w*|naukri\w*|log)")
UNITS = (r"(?:units?|scooters?|bikes?|motorcycles?|cars?|vehicles?|trucks?|bus(?:es)?|"
         r"tractors?|phones?|devices?|pack(?:s|ets?)?|bottles?|jars?|tins?|box(?:es)?|"
         r"batch(?:es)?|strips?|tablets?|vials?|doses?|kits?|batter(?:y|ies)|pieces?|"
         r"products?|items?|appliances?|panels?|machines?|meters?)")
COUNTED = re.compile(rf"^\s*(?:\w+\s+){{0,3}}?(?:{PEOPLE}|{UNITS})\b", re.I)

# Numbers that are not an event's size: percentages, periods, places and labels.
NOT_A_SIZE_AFTER = re.compile(
    r"^\s*(?:%|per ?cent\b|(?:per|a|each) (?:share|unit|month|year|day)\b|percentage|pc\b|basis points|bps\b|fisadi|pratishat|"
    r"-?\s*(?:days?|weeks?|months?|years?|hours?|minutes?|am|pm|km|kg|mw|gw|degrees|"
    r"times|states|cities|countries|districts|plants?|factories|stores|dealers\w*|models?|"
    r"jan\w*|feb\w*|mar(?:ch)?|apr\w*|may|june?|july?|aug\w*|sept?\w*|oct\w*|nov\w*|dec\w*)"
    r"\b)", re.I)
NOT_A_SIZE_BEFORE = re.compile(
    r"\b(?:section|phase|chapter|no\.?|model|version|level|bs|fy|quarter|"
    r"jan\w*|feb\w*|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug\w*|sept?\w*|oct\w*|nov\w*|"
    r"dec\w*)\s*$", re.I)
# Introduces the earlier or compared figure: "not 12,000", "from 140 crore".
OLD_BEFORE = re.compile(
    r"\b(?:not|instead of|rather than|from|against|versus|vs\.?|than|earlier|previously|"
    r"compared (?:to|with)|by)\s+(?:the |an? |about |around |nearly |earlier |previous )*$",
    re.I)
OLD_AFTER = re.compile(r"^[^.,;]{0,25}\b(?:reported|stated|announced) (?:earlier|previously)",
                       re.I)

CONTEXT = {
    "results": r"profit|revenue|sales|income|earnings|turnover|loss|munafa|ebitda",
    "order_win": r"worth|valued?|order|contract|deal|tender|project",
    "acquisition": r"worth|valued?|for|deal|stake|acqui\w+",
    "regulatory": r"fine[ds]?|penalty|penalties|worth|dues",
    "fire": r"loss(?:es)?|damages?|worth|injur\w+|kill\w+",
    "recall": r"recall\w*|covers?|affect\w*|involv\w+|wapas|call\w* back",
    "layoffs": r"lay|laid|layoffs?|cuts?|cutting|sack\w*|fir(?:ed|es|ing)|retrench\w*|"
               r"eliminat\w+|affect\w*|nikal\w*|chhatni",
}
MONEY, COUNT = "money", "count"
KINDS = {"results": (MONEY,), "order_win": (MONEY, COUNT), "acquisition": (MONEY,),
         "regulatory": (MONEY,), "fire": (MONEY, COUNT), "other": (MONEY,),
         "recall": (COUNT,), "layoffs": (COUNT,)}
COUNT_ONLY = {"recall", "layoffs"}


class Figure(NamedTuple):
    start: int
    end: int
    amount: float     # with lakh and crore written out
    in_rupees: bool   # a currency is stated
    scaled: bool      # lakh or crore, which usually means money
    counted: bool     # a noun such as "scooters" follows
    is_old: bool

    def as_kind(self, kind: str) -> float | int:
        return _tidy(self.amount / 1e7 if kind == MONEY else self.amount)

    def fits(self, kind: str, event_type: str) -> bool:
        if kind == MONEY:
            return self.in_rupees or (self.scaled and not self.counted)
        # "A recall of 1.2 lakh" counts units, although "an order of 1.2 lakh" does not.
        return not self.in_rupees and (not self.scaled or self.counted
                                       or event_type in COUNT_ONLY)


def figures(text: str) -> list[Figure]:
    """Numbers in the text that could be the size of something."""
    found = []
    for match in NUMBER.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        number, scale = match["number"], (match["scale"] or "").lower()
        scale = scale if scale in SCALES else scale.rstrip("s")
        counted = bool(COUNTED.match(after))
        in_rupees = bool(match["currency"] or re.match(r"\s*(?:rupees|rupaye)\b", after, re.I))
        if NOT_A_SIZE_AFTER.match(after):
            continue
        if NOT_A_SIZE_BEFORE.search(before) and not (scale or in_rupees):
            continue
        if re.search(r"[$€£]\s*$", before) or re.match(r"\s*(?:us )?(?:dollars|euros)", after, re.I):
            continue  # no exchange rate, so the size in crore is unknown
        if re.match(r"\s*(?:-|–|to\s)\s*(?:₹|rs\.?)?\s*\d", after, re.I) \
                and not re.search(r"\bfrom\s+$", before, re.I):
            continue  # a range such as 200-300 has no single value
        if re.search(r"\d\s*(?:crore|lakh)?\s*(?:-|–|to)\s*$|\bbetween\s[^,;]*\band\s*$",
                         before, re.I) \
                and not re.search(r"\b(?:from|not)\b|\bby\b", before, re.I):
            continue
        if not (scale or in_rupees or counted) and re.fullmatch(r"(?:19|20)\d\d", number):
            continue  # a year
        amount = float(number.replace(",", "")) * SCALES.get(scale, 1)
        found.append(Figure(match.start(), match.end(), amount, in_rupees,
                            scale in RUPEE_SCALES, counted,
                            bool(OLD_BEFORE.search(before) or OLD_AFTER.match(after))))
    return found


def main_value(event_type: str, event_text: str, other_texts: Sequence[str]) -> float | None:
    """The event's number, or None when there is none or the choice is unclear."""
    for kind in KINDS[event_type]:
        context = CONTEXT.get(event_type)
        for text in (event_text, *other_texts):
            candidates = [f for f in figures(text) if not f.is_old and f.fits(kind, event_type)]
            if context:
                close = [f for f in candidates if _near(text, f, context)]
                if close:
                    return close[0].as_kind(kind)
            # Without a word linking the number to the event, only an unambiguous
            # number in the sentence that reports the event is accepted.
            if text is event_text and len({f.amount for f in candidates}) == 1:
                if kind == MONEY or event_type in COUNT_ONLY or candidates[0].counted:
                    return candidates[0].as_kind(kind)
    return None


def replaced_values(text: str) -> set[float]:
    """Figures the text says are out of date, read both as crore and as a count."""
    return {f.as_kind(kind) for f in figures(text) if f.is_old for kind in (MONEY, COUNT)}


def _near(text: str, figure: Figure, context: str) -> bool:
    window = text[max(0, figure.start - 45):figure.end + 25]
    return bool(re.search(rf"\b(?:{context})\b", window, re.I))


def _tidy(value: float) -> float | int:
    value = round(value, 6)
    return int(value) if value == int(value) else value


# --- Tables: cleaning puts each row on its own line, "Quarter Revenue (crore)" / "Q3 482".

HEADING_UNIT = re.compile(r"\((?:in\s+)?(?:₹|rs\.?|inr)?\s*(crores?|cr|lakhs?|lacs?)\)", re.I)


def table_value(lines: Sequence[str]) -> float | None:
    """The newest row's first figure under a heading that states a rupee unit."""
    for index, line in enumerate(lines):
        heading = HEADING_UNIT.search(line)
        if not heading or any(True for _ in NUMBER.finditer(line)):
            continue
        scale = SCALES[heading[1].lower().rstrip("s")]
        best = None
        for row in lines[index + 1:]:
            cells = [m["number"] for m in NUMBER.finditer(row)
                     if not re.fullmatch(r"(?:19|20)\d\d", m["number"])]
            if not cells or row.rstrip().endswith("."):
                break
            candidate = (_quarter(row), float(cells[0].replace(",", "")) * scale / 1e7)
            if best is None or candidate[0] > best[0]:
                best = candidate
        if best:
            return _tidy(best[1])
    return None


def _quarter(row: str) -> tuple[int, int]:
    year = re.search(r"\b(?:FY\s?'?|20)(\d\d)\b", row, re.I)
    quarter = re.search(r"\bQ([1-4])\b", row, re.I)
    return int(year[1]) if year else 0, int(quarter[1]) if quarter else 0
