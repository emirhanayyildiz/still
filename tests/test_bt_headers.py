"""Loose headers the Bluetooth receiver has always accepted keep working."""

import io
import json

import pytest

from timetrack import db
from timetrack.phone import bt_receiver as bt

T0 = 1793376000000
LINES = [f"time={T0} type=ACTIVITY_RESUMED package=com.x class=com.x.Main",
         f"time={T0 + 60_000} type=ACTIVITY_PAUSED package=com.x class=com.x.Main"]


def upload(header, lines=LINES):
    return io.BytesIO((json.dumps(header) + "\n" + "".join(ln + "\n" for ln in lines) + "END\n").encode())


@pytest.mark.parametrize("header", [
    {"v": 2},
    {"now": str(T0 + 300_000)},
    {"now": T0 + 300_000.5},
    {"now": 10**20},
    {"installed": None},
    {"installed": []},
    {"installed": {"com.x": 1793000000000.5}},
    {"installed": {"com.x": False}},
    {"now": 0, "installed": "junk"},
])
def test_loose_header_is_still_accepted(tmp_path, header):
    head = {"v": 1, "token": "T", "now": T0 + 300_000, **header}
    r = bt.handle(upload(head), db.connect(tmp_path / "t.db"), "T")
    assert r == {"ok": True, "new": 1, "updated": 0, "events": 2, "keep_from": T0 + 60_000}


def test_header_without_now(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    r = bt.handle(upload({"token": "T"}, LINES[:1]), conn, "T")
    assert r == {"ok": True, "new": 0, "updated": 0, "events": 1, "keep_from": T0}
    assert db.get_meta(conn, "phone_last_sync") is None
