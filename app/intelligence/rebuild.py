"""Derive mentions and events again from the stored articles.

Everything is rebuilt instead of patched. A correction, a withdrawal, a changed alias
or a changed rule then needs no special case, and the result never depends on the
order in which articles arrived. The caller owns the transaction.
"""
import sqlite3

from app import db
from app.intelligence.companies import CompanyIndex
from app.intelligence.events import Report, consolidate
from app.intelligence.extract import extract
from app.intelligence.text import without_instructions


def rebuild(connection: sqlite3.Connection) -> None:
    companies = db.companies(connection)
    index = CompanyIndex(companies)
    hidden = db.deleted_pairs(connection)
    db.replace_mentions(connection, (
        (article_id, *mention)
        for article_id, headline, body in db.published_articles(connection)
        for mention in extract(headline, body, index)
        if (article_id, mention.ticker) not in hidden))
    rebuild_events(connection, [c.ticker for c in companies])


def rebuild_events(connection: sqlite3.Connection, tickers: list[str]) -> None:
    """Enough after a deletion, which changes no article."""
    names = {c.ticker: [c.name, *c.aliases] for c in db.companies(connection)}
    for ticker in tickers:
        rows = db.visible_mentions(connection, ticker)
        reports = [Report(row["article_id"], row["event_type"], row["status"], row["value"],
                          bool(row["is_correction"]), row["published_at"],
                          # In a story about several companies only the quote is ours.
                          without_instructions(row["body_text"]) if row["companies"] == 1
                          else row["quote"])
                   for row in rows]
        # Only its own sentence is compared, because the rest is about the main event.
        reports += [Report(row["article_id"], row["event_type"], row["status"], row["value"],
                           False, row["published_at"], row["quote"])
                    for row in db.second_events(connection, ticker)]
        db.replace_events(connection, ticker, consolidate(reports, names.get(ticker, ())))
