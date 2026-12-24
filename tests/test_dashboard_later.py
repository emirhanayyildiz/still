"""The dashboard's Later tab."""

import pytest

from timetrack import db
from timetrack.dashboard import later


@pytest.fixture
def path(tmp_path):
    return tmp_path / "t.db"


def test_items_newest_first_and_only_web_links_are_clickable(path):
    conn = db.connect(path)
    db.add_later(conn, "javascript:alert(1)", 1.0)
    db.add_later(conn, " https://example.com/a ", 2.0)
    db.add_later(conn, "<b>milk</b>", 3.0)
    got = later.items(conn)
    assert [i.text for i in got] == ["<b>milk</b>", " https://example.com/a ", "javascript:alert(1)"]
    assert [i.link for i in got] == [None, "https://example.com/a", None]


def _page(db_path):
    import streamlit as st

    from timetrack import db
    from timetrack.dashboard import later
    later.render(st, db.connect(db_path))


def test_render_lists_items_and_done_removes_one(path):
    from streamlit.testing.v1 import AppTest
    conn = db.connect(path)
    keep = db.add_later(conn, "https://example.com/keep", 1.0)
    gone = db.add_later(conn, "**not bold** <i>x</i>", 2.0)
    at = AppTest.from_function(_page, args=(str(path),)).run()
    assert not at.exception
    assert [t.value for t in at.text] == ["**not bold** <i>x</i>", "https://example.com/keep"]
    at.button(key=f"later_done_{gone}").click().run()
    assert [r["id"] for r in db.later_waiting(conn)] == [keep]
    assert [t.value for t in at.text] == ["https://example.com/keep"]
