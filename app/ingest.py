"""One ingestion run: read the whole feed, choose versions, store, then derive events."""
import logging
from pathlib import Path

from app import db
from app.articles import Article, parse_article, parse_company, record_id
from app.feed import FeedClient
from app.intelligence.rebuild import rebuild
from app.schemas import IngestResponse

log = logging.getLogger(__name__)


def run(path: Path, feed: FeedClient) -> IngestResponse:
    """Everything is fetched before the database is opened. A feed that fails half
    way therefore changes nothing, and no lock is held during slow requests."""
    companies = [c for c in map(parse_company, feed.companies()) if c]
    articles, rejected = select_articles(feed.articles())
    with db.connect(path) as connection:
        db.save_companies(connection, companies)
        db.save_articles(connection, articles)
        rebuild(connection)  # same transaction: readers never see half of an update
    return IngestResponse(stored=len(articles), rejected=rejected)


def select_articles(records) -> tuple[list[Article], list[str]]:
    """The highest valid version of each article, and the ids of invalid records.

    Records are validated before versions are compared, so an invalid newer version
    never replaces a valid older one. Its id is still reported as rejected.
    """
    newest: dict[str, Article] = {}
    rejected: dict[str, None] = {}  # a dict keeps feed order without repeats
    for record in records:
        article = parse_article(record)
        if article is None:
            article_id = record_id(record)
            log.warning("rejected feed record with id %r", article_id)
            if article_id is not None:
                rejected[article_id] = None
        elif article.id not in newest or article.version > newest[article.id].version:
            newest[article.id] = article
    return list(newest.values()), list(rejected)
