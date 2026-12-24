import io
import json

from timetrack import db
from timetrack.phone import bt_receiver as bt

UPLOAD = [
    "time=1793376000000 type=SCREEN_INTERACTIVE package=android",
    "time=1793376001000 type=KEYGUARD_HIDDEN package=android",
    "time=1793376002000 type=ACTIVITY_RESUMED package=com.instagram.android class=com.instagram.mainactivity.InstagramMainActivity",
    "time=1793376302000 type=ACTIVITY_PAUSED package=com.instagram.android class=com.instagram.mainactivity.InstagramMainActivity",
    "time=1793376303000 type=ACTIVITY_RESUMED package=com.whatsapp class=com.whatsapp.HomeActivity",
]


def upload(lines, tok="ABCD1234", now=1793376400000, installed=None):
    head = {"v": 1, "token": tok, "device": "test", "now": now, "installed": installed or {}}
    return io.BytesIO((json.dumps(head) + "\n" + "\n".join(lines) + "\nEND\n").encode())


def test_rejects_wrong_token(tmp_path):
    r = bt.handle(upload(UPLOAD, tok="nope"), db.connect(tmp_path / "t.db"), "ABCD1234")
    assert r["ok"] is False and "token" in r["error"]


def test_stores_sessions_and_keeps_open_session_for_next_batch(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    r = bt.handle(upload(UPLOAD), conn, "ABCD1234")
    assert r["ok"] and r["new"] == 2 and r["events"] == 5
    assert r["keep_from"] == 1793376303000              # WhatsApp still open -> phone keeps it
    # next batch re-sends WhatsApp's start and its pause: the same session is extended, not duplicated
    nxt = UPLOAD[4:] + ["time=1793376603000 type=ACTIVITY_PAUSED package=com.whatsapp class=com.whatsapp.HomeActivity"]
    r2 = bt.handle(upload(nxt, now=1793376700000), conn, "ABCD1234")
    assert r2["new"] == 0 and r2["updated"] == 1
    wa = conn.execute("SELECT end_ts - start_ts FROM sessions WHERE app_id='com.whatsapp'").fetchall()
    assert [round(x[0]) for x in wa] == [300]
    assert conn.execute("SELECT COUNT(*) FROM phone_events WHERE kind='unlock'").fetchone()[0] == 1


def test_install_state_is_recorded(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    bt.handle(upload([], installed={"com.instagram.android": 1793300000000}), conn, "ABCD1234")
    bt.handle(upload([], now=1793500000000, installed={"com.instagram.android": None}), conn, "ABCD1234")
    kinds = [r[0] for r in conn.execute("SELECT kind FROM phone_events ORDER BY ts")]
    assert kinds == ["install", "uninstall"]
