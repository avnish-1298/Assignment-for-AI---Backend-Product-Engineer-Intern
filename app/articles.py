"""Turn untrusted feed records into clean values, or reject them."""
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import NamedTuple

STATUSES = {"published", "withdrawn"}
MAX_VERSION = 2 ** 63 - 1  # the largest integer SQLite can hold

BLOCK_TAGS = {"address", "article", "blockquote", "br", "dd", "div", "dl", "dt",
              "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li",
              "ol", "p", "pre", "section", "table", "tr", "ul"}
CELL_TAGS = {"td", "th"}
HIDDEN_TAGS = {"script", "style"}


class Article(NamedTuple):
    """Field names match the columns of the articles table."""
    id: str
    version: int
    status: str
    headline: str
    body_raw: str
    body_text: str
    source: str | None
    published_at: str


class Company(NamedTuple):
    ticker: str
    name: str
    aliases: list[str]


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in HIDDEN_TAGS:
            self.hidden = True
        self._separate(tag)

    def handle_endtag(self, tag):
        if tag in HIDDEN_TAGS:
            self.hidden = False
        self._separate(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def _separate(self, tag):
        # Only whitespace is added, so quotes remain exact words from the body.
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in CELL_TAGS:
            self.parts.append(" ")


def clean_text(raw: str) -> str:
    """Remove tags, decode entities and tidy whitespace; one line per block."""
    parser = _TextExtractor()
    parser.feed(raw)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def is_text(value: object) -> bool:
    """A non-blank string that can be stored. JSON allows lone surrogates such as
    "\\ud800", which cannot be encoded as UTF-8 and would crash SQLite."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def is_iso_8601(value: object) -> bool:
    # fromisoformat() accepts any character between date and time, hence the
    # check on the characters.
    if not isinstance(value, str) or not re.fullmatch(r"[0-9TWZ:.,+-]+", value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def record_id(record: object) -> str | None:
    """The id to report for a record, if it has a usable one."""
    value = record.get("id") if isinstance(record, dict) else None
    return value if is_text(value) else None


def parse_article(record: object) -> Article | None:
    """A valid article, or None. Withdrawals follow the same rules."""
    article_id = record_id(record)
    if article_id is None:
        return None
    version, status = record.get("version"), record.get("status")
    headline, body = record.get("headline"), record.get("body")
    source, published_at = record.get("source"), record.get("published_at")

    if type(version) is not int or not 0 <= version <= MAX_VERSION:  # bool is an int
        return None
    if not isinstance(status, str) or status not in STATUSES:
        return None
    if not (is_text(headline) and is_text(body) and is_iso_8601(published_at)):
        return None
    headline_text, body_text = " ".join(clean_text(headline).split()), clean_text(body)
    # Entities can decode to nothing useful, so check again after cleaning.
    if not (is_text(headline_text) and is_text(body_text)):
        return None
    return Article(article_id, version, status, headline_text, body, body_text,
                   source if is_text(source) else None, published_at)


def parse_company(record: object) -> Company | None:
    if not isinstance(record, dict):
        return None
    ticker, name, aliases = record.get("ticker"), record.get("name"), record.get("aliases")
    if not (is_text(ticker) and is_text(name)):
        return None
    aliases = aliases if isinstance(aliases, list) else []
    return Company(ticker, name, [alias for alias in aliases if is_text(alias)])
