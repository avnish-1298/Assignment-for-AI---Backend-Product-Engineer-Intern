"""Validation and cleaning of single records."""
import pytest

from app.articles import clean_text, parse_article, parse_company

VALID = {"id": "a1", "version": 1, "status": "published", "headline": "Head",
         "body": "Body text.", "source": "Wire", "published_at": "2026-01-02T09:30:00+05:30"}


def test_valid_record():
    article = parse_article(VALID)
    assert article._asdict() == {
        "id": "a1", "version": 1, "status": "published", "headline": "Head",
        "body_raw": "Body text.", "body_text": "Body text.", "source": "Wire",
        "published_at": "2026-01-02T09:30:00+05:30"}


@pytest.mark.parametrize("field", ["id", "version", "status", "headline", "body",
                                   "published_at"])
def test_missing_or_null_field_is_rejected(field):
    assert parse_article({k: v for k, v in VALID.items() if k != field}) is None
    assert parse_article({**VALID, field: None}) is None


@pytest.mark.parametrize("change", [
    {"id": ""}, {"id": 7}, {"headline": ""}, {"headline": "  "}, {"headline": ["x"]},
    {"body": ""}, {"body": "<p> </p>"}, {"body": {"text": "x"}}, {"body": "bad \ud800"},
    {"version": "2"}, {"version": True}, {"version": 1.5}, {"version": -1},
    {"version": 2 ** 63}, {"status": "draft"}, {"status": []},
    {"published_at": "05/11/2026"}, {"published_at": ""}, {"published_at": 1762300000},
    {"published_at": "2026-13-01"}, {"published_at": "2026-02-30T10:00:00Z"},
    {"published_at": "2026-01-02x09:30:00"}, {"published_at": "yesterday"},
], ids=repr)
def test_bad_value_is_rejected(change):
    assert parse_article({**VALID, **change}) is None


@pytest.mark.parametrize("record", [None, "text", 5, []])
def test_record_that_is_not_an_object_is_rejected(record):
    assert parse_article(record) is None
    assert parse_company(record) is None


@pytest.mark.parametrize("date", ["2026-01-02", "2026-01-02T09:30:00Z",
                                  "2026-01-02T09:30:00.123+05:30", "2026-01-02T09:30"])
def test_iso_dates_are_accepted(date):
    assert parse_article({**VALID, "published_at": date}).published_at == date


def test_missing_source_is_allowed():
    assert parse_article({**VALID, "source": None}).source is None


@pytest.mark.parametrize("raw, text", [
    ("Plain text.", "Plain text."),
    ("<p>One &amp; two.</p><p>Three.</p>", "One & two.\nThree."),
    ("<table><tr><td>Q1</td><td>50</td></tr><tr><td>Q2</td><td>60</td></tr></table>",
     "Q1 50\nQ2 60"),
    ("a<br>b", "a\nb"),
    ("<b>bold</b>er &nbsp; word", "bolder word"),
    ("<style>p{}</style>Seen<script>alert(1)</script>", "Seen"),
    ("Margin < 5% and <10% growth", "Margin < 5% and <10% growth"),
    ("&lt;b&gt; is a tag", "<b> is a tag"),
    ("लाभ बढ़ा &amp; ₹50 crore", "लाभ बढ़ा & ₹50 crore")])
def test_clean_text(raw, text):
    assert clean_text(raw) == text


def test_company_keeps_only_usable_aliases():
    company = parse_company({"ticker": "AAAA", "name": "Alpha", "aliases": ["Al", 3, ""]})
    assert company.aliases == ["Al"]
    assert parse_company({"ticker": "AAAA"}) is None
