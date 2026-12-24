import json

import pytest

from timetrack import db
from timetrack.phone import dumpsys
from timetrack.phone.ingest import IngestError, format_events, ingest_text

T0 = 1793376000000                                   # base time, ms
MIN = 60_000
IG = "package=com.instagram.android class=com.instagram.mainactivity.InstagramMainActivity"


def line(offset_ms, etype, rest=IG):
    return f"time={T0 + offset_ms} type={etype} {rest}"


def payload(lines=(), now_ms=T0 + 5 * MIN, **header):
    head = {"v": 1, "device": "test", "now_ms": now_ms, "installed": {}, **header}
    return json.dumps(head) + "\n" + "".join(ln + "\n" for ln in lines)


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def counts(conn):
    return tuple(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("sessions", "phone_events", "meta"))


def test_format_events_roundtrip():
    events = dumpsys.parse_events("\n".join([
        line(1, "ACTIVITY_RESUMED", IG + " instanceId=58312"),       # odd ms must survive the float trip
        line(1, "NOTIFICATION_INTERRUPTION", "package=com.whatsapp"),
        line(2007, "ACTIVITY_PAUSED", IG + " instanceId=58312"),
        line(3000, "SCREEN_NON_INTERACTIVE", "package=android"),
        line(4000, "ACTIVITY_RESUMED", 'package=com.x class="com.x.Odd Name"'),
    ]))
    text = format_events(events)
    assert text.endswith("\n") and len(text.splitlines()) == 5
    assert text.splitlines()[0].startswith(f"time={T0 + 1} type=")
    assert dumpsys.parse_events(text) == events
    assert format_events(dumpsys.parse_events(text)) == text
    assert format_events([]) == ""


def test_session_spanning_three_blobs_is_one_row(conn):
    first = ingest_text(conn, payload([line(0, "ACTIVITY_RESUMED")], now_ms=T0 + 5 * MIN))
    assert first.new == 1 and first.keep_from_ms == T0 and first.last_event_ms == T0
    note = line(7 * MIN, "NOTIFICATION_INTERRUPTION", "package=com.whatsapp")
    second = ingest_text(conn, payload([note], now_ms=T0 + 10 * MIN), carry=first.carry)
    assert second.new == 0 and second.updated == 1 and second.events == 2
    third = ingest_text(conn, payload([line(12 * MIN, "ACTIVITY_PAUSED")], now_ms=T0 + 13 * MIN),
                        carry=second.carry)
    assert third.carry == "" and third.keep_from_ms == T0 + 12 * MIN
    rows = conn.execute("SELECT end_ts - start_ts, source FROM sessions "
                        "WHERE app_id='com.instagram.android'").fetchall()
    assert [(round(r[0]), r[1]) for r in rows] == [(720, "phone-app")]
    assert conn.execute("SELECT COUNT(*) FROM phone_events").fetchone()[0] == 1


def test_no_open_session_means_empty_carry(conn):
    res = ingest_text(conn, payload([line(0, "ACTIVITY_RESUMED"),
                                     line(MIN, "SCREEN_NON_INTERACTIVE", "package=android")]))
    assert res.carry == "" and res.keep_from_ms == T0 + MIN


def test_empty_upload(conn):
    res = ingest_text(conn, payload())
    assert (res.new, res.updated, res.events, res.carry, res.last_event_ms) == (0, 0, 0, "", None)
    assert res.keep_from_ms == T0 + 5 * MIN


def test_unknown_now_stores_no_open_session_or_sync_time(conn):
    res = ingest_text(conn, payload([line(0, "ACTIVITY_RESUMED")], now_ms=0,
                                    installed={"com.instagram.android": None}))
    assert res.new == 0 and res.carry and res.keep_from_ms == T0
    assert counts(conn) == (0, 0, 0)
    assert ingest_text(conn, payload(now_ms=0)).keep_from_ms == 0


def test_installs_recorded(conn):
    ingest_text(conn, payload(installed={"com.instagram.android": 1793000000000}))
    kinds = [r[0] for r in conn.execute("SELECT kind FROM phone_events ORDER BY ts")]
    assert kinds == ["install"]


def test_last_sync_only_moves_forward(conn):
    ingest_text(conn, payload(now_ms=T0 + 10 * MIN))
    ingest_text(conn, payload(now_ms=T0 + MIN))          # an old quarantined blob, retried later
    assert float(db.get_meta(conn, "phone_last_sync")) == (T0 + 10 * MIN) / 1000
    ingest_text(conn, payload(now_ms=T0 + 11 * MIN))
    assert float(db.get_meta(conn, "phone_last_sync")) == (T0 + 11 * MIN) / 1000


def head(**kw):
    return json.dumps({"v": 1, "now_ms": T0, **kw})


@pytest.mark.parametrize("header", [
    "not json",
    "",
    "[" * 100_000,
    "[1]",
    '"v"',
    "null",
    json.dumps({"now_ms": T0}),
    head(v=2),
    head(v=True),
    json.dumps({"v": 1}),
    head(now_ms=None),
    head(now_ms=str(T0)),
    head(now_ms=1.5),
    head(now_ms=True),
    head(now_ms=10**20),
    head(now_ms=10**400),
    head(installed=None),
    head(installed=[]),
    head(installed="com.x"),
    head(installed={"com.x": "yesterday"}),
    head(installed={"com.x": 1.5}),
    head(installed={"com.x": True}),
    head(installed={"com.x": 10**20}),
    head(installed={"com.x": -(10**14)}),
    head(installed={"\ud800": None}),
], ids=lambda h: h[:40])
def test_bad_header_raises_and_writes_nothing(conn, header):
    text = header + "\n" + line(0, "ACTIVITY_RESUMED") + "\n" + line(MIN, "ACTIVITY_PAUSED") + "\n"
    with pytest.raises(IngestError):
        ingest_text(conn, text)
    assert counts(conn) == (0, 0, 0)


@pytest.mark.parametrize("raw", ["9" * 20, "9" * 400, "9" * 5000, "²"],
                         ids=["year-too-big", "float-overflow", "int-limit", "unicode-digit"])
def test_bad_event_time_raises_and_writes_nothing(conn, raw):
    bad = f"time={raw} type=ACTIVITY_PAUSED {IG}"
    with pytest.raises(IngestError):
        ingest_text(conn, payload([line(0, "ACTIVITY_RESUMED"), bad]))
    assert counts(conn) == (0, 0, 0)
