"""The `later` table: items saved for later, mostly from the phone."""

import pytest

from timetrack import db


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def test_add_list_newest_first_and_done(conn):
    a = db.add_later(conn, "first", 100.0)
    b = db.add_later(conn, "second", 200.0)
    assert [r["id"] for r in db.later_waiting(conn)] == [b, a]
    assert db.later_count(conn) == 2
    assert db.later_done(conn, a, 300.0) is True
    assert db.later_done(conn, a, 400.0) is False          # already done
    assert db.later_done(conn, 999, 400.0) is False
    assert [r["text"] for r in db.later_waiting(conn)] == ["second"]
    assert db.later_get(conn, a)["done_at"] == 300.0
    assert db.later_count(conn) == 1


def test_limit(conn):
    for i in range(5):
        db.add_later(conn, str(i), float(i))
    assert [r["text"] for r in db.later_waiting(conn, 2)] == ["4", "3"]


def test_existing_database_gets_the_table(tmp_path):
    path = tmp_path / "old.db"
    import sqlite3
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    old.commit()
    old.close()
    conn = db.connect(path)
    db.add_later(conn, "x", 1.0)
    assert db.later_count(conn) == 1
