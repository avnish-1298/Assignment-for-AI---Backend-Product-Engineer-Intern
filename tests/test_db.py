"""Storage guarantees that later phases rely on."""
import sqlite3

import pytest

from app import db


def test_tombstone_hides_a_shared_article_from_one_company_only(seeded):
    with db.connect(seeded) as c:
        c.execute("INSERT INTO deletions VALUES ('x1', 'AAAA')")
        assert db.sentiment(c, "AAAA") == []
        assert len(db.sentiment(c, "BBBB")) == 1


def test_withdrawn_article_gives_no_sentiment(seeded):
    with db.connect(seeded) as c:
        c.execute("UPDATE articles SET status = 'withdrawn'")
        assert db.sentiment(c, "BBBB") == []


def test_tombstone_survives_removal_of_the_article(seeded):
    with db.connect(seeded) as c:
        c.execute("INSERT INTO deletions VALUES ('x1', 'AAAA')")
        c.execute("DELETE FROM articles")
        assert c.execute("SELECT COUNT(*) FROM deletions WHERE article_id='x1'").fetchone()[0] == 1


def test_error_rolls_back_the_whole_change(seeded):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect(seeded) as c:
            db.reset(c)
            c.execute("INSERT INTO mentions VALUES"
                      " ('ghost', 'AAAA', 'other', 'confirmed', NULL, 0, 'neutral', 'q')")
    with db.connect(seeded) as c:
        assert c.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1


def test_init_twice_keeps_data(seeded):
    db.init(seeded)
    with db.connect(seeded) as c:
        assert len(db.timeline(c, "AAAA")) == 1
