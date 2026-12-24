from pathlib import Path

from timetrack import config as cfgmod
from timetrack import db
from timetrack.phone import aw_import, dumpsys
from timetrack.phone.sync import import_aw, import_dump

FIX = Path(__file__).parent / "fixtures"
DUMP = FIX / "dumpsys_usagestats_sample.txt"
AW = FIX / "aw_android_export.json"
IGNORE = cfgmod.config()["phone"]["ignore"]


def sessions(**kw):
    return dumpsys.build_sessions(dumpsys.parse_events(DUMP.read_text()), ignore=IGNORE, **kw)


def test_parse_events_dedupes_history_and_recent_views():
    events = dumpsys.parse_events(DUMP.read_text())
    resumes = [e for e in events if e.type == "ACTIVITY_RESUMED" and e.instance == "58312"]
    assert len(resumes) == 1
    assert events == sorted(events, key=lambda e: e.ts)
    assert events[0].ts == 1761899000.0


def test_pretty_dates_and_numeric_types_parse():
    from zoneinfo import ZoneInfo
    text = 'time="2026-10-31 10:00:00" type=1 package=com.x class=a.B flags=0x0'
    (e,) = dumpsys.parse_events(text, ZoneInfo("Asia/Kolkata"))
    assert e.type == "ACTIVITY_RESUMED" and e.package == "com.x"
    from datetime import datetime, timezone
    assert e.ts == datetime(2026, 10, 31, 4, 30, tzinfo=timezone.utc).timestamp()


def test_events_at_the_same_instant_keep_their_line_order():
    pkgs = [f"com.app{i}" for i in range(50)]
    text = "\n".join(f"time=1793376000000 type=NOTIFICATION_INTERRUPTION package={p}" for p in pkgs)
    assert [e.package for e in dumpsys.parse_events(text)] == pkgs


def test_sessions_pair_resume_pause_and_skip_launcher():
    s = sessions()
    got = [(x.app_id, x.start_ts, x.end_ts) for x in s]
    assert ("com.instagram.android", 1761899005.1, 1761899605.1) in got
    assert ("com.whatsapp", 1761899605.2, 1761899665.2) in got
    assert all(x.app_id != "com.sec.android.app.launcher" for x in s)


def test_screen_off_ends_session_without_pause():
    yt = [x for x in sessions() if x.app_id == "com.google.android.youtube"]
    assert [(x.start_ts, x.end_ts) for x in yt] == [(1761899665.4, 1761900565.4)]


def test_activity_change_inside_app_splits_and_records_screen():
    ig = [x for x in sessions(now=1761901300.0) if x.app_id == "com.instagram.android"]
    assert [x.detail for x in ig[-2:]] == ["InstagramMainActivity", "ReelViewerActivity"]
    assert ig[-1].end_ts == 1761901300.0           # still open at dump time -> ends "now"


def test_open_session_without_now_is_left_out():
    assert all(x.detail != "ReelViewerActivity" for x in sessions())


def test_startup_drops_session_with_unknown_end():
    text = "\n".join([
        "time=1000000 type=ACTIVITY_RESUMED package=com.a class=A flags=0x0",
        "time=2000000 type=DEVICE_STARTUP package=android flags=0x0",
        "time=2001000 type=ACTIVITY_RESUMED package=com.b class=B flags=0x0",
        "time=2061000 type=ACTIVITY_PAUSED package=com.b class=B flags=0x0",
    ])
    s = dumpsys.build_sessions(dumpsys.parse_events(text))
    assert [(x.app_id, x.duration) for x in s] == [("com.b", 60.0)]


def test_phone_events_unlocks_and_notifications():
    ev = dumpsys.phone_events(dumpsys.parse_events(DUMP.read_text()))
    kinds = [k for _, k, _, _ in ev]
    assert kinds.count("unlock") == 2
    assert ("notification" in kinds) and any(p == "com.whatsapp" for _, k, p, _ in ev if k == "notification")


def test_import_dump_is_idempotent_and_categorized(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    r1 = import_dump(conn, DUMP)
    r2 = import_dump(conn, DUMP)
    assert r1.new == 4 and r2.new == 0 and r2.events == 0   # IG feed, WhatsApp, YouTube, IG feed
    row = conn.execute("SELECT title, category, score FROM sessions WHERE app_id='com.instagram.android'").fetchone()
    assert tuple(row) == ("Instagram", "Social/Distraction", -2)


def test_aw_import_reads_android_buckets_only():
    sessions, events, names = aw_import.load(AW)
    assert [s.app_id for s in sessions] == ["com.instagram.android", "com.whatsapp", "com.example.bank"]
    assert sessions[0].duration == 300.5
    assert len(events) == 2 and all(e[1] == "unlock" for e in events)
    assert names["com.example.bank"] == "Example Bank"


def test_aw_import_uses_export_names_and_skips_overlap_with_dumpsys(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    # A dumpsys session for Instagram overlapping the aw-android one
    db.upsert_sessions(conn, [db.Session(1793376000.0, 1793376290.0, "phone", "com.instagram.android",
                                         source="dumpsys", dedupe_key="phone:com.instagram.android:x")])
    r = import_aw(conn, AW)
    assert r.new == 2
    assert import_aw(conn, AW).new == 0
    title = conn.execute("SELECT title FROM sessions WHERE app_id='com.example.bank'").fetchone()[0]
    assert title == "Example Bank"


def test_install_tracking_detects_delete_reinstall_cycles(tmp_path):
    from timetrack.insights.engine import reinstall_cycles
    from timetrack.phone.sync import record_installs
    conn = db.connect(tmp_path / "t.db")
    ig = "com.instagram.android"
    record_installs(conn, {ig: "2026-11-01 10:00:00"}, now=1_793_500_000)
    record_installs(conn, {ig: None}, now=1_793_600_000)                     # deleted
    record_installs(conn, {ig: None}, now=1_793_601_800)                     # still deleted: no new event
    record_installs(conn, {ig: "2026-11-05 10:00:00"}, now=1_793_900_000)    # back
    record_installs(conn, {ig: "2026-11-05 10:00:00"}, now=1_793_901_800)    # same install: deduped
    (r,) = reinstall_cycles(conn).itertuples()
    assert (r.app, r.installs, r.uninstalls, r.deleted_now) == ("Instagram", 2, 1, False)
    assert r.median_gap_h > 0
