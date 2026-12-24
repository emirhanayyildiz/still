"""The summary snapshot the laptop encrypts for the phone app: shape, privacy, windows."""

import gzip
import json
from datetime import date, datetime, timedelta

import pytest

from timetrack import config as cfgmod
from timetrack import db, demo
from timetrack.insights import data
from timetrack.relay import snapshot

CFG = cfgmod.config()
TZ = data.local_tz()
DAY = date(2026, 10, 26)            # a Monday


def at(h: float, d: date = DAY) -> float:
    return (datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(hours=h)).timestamp()


NOW = at(27)                        # 3am the next morning: still logical DAY


def S(h0, h1, device="laptop", app="kitty", title="t", score=2, cat="Work/Code", site=None, d=DAY, **kw):
    return db.Session(at(h0, d), at(h1, d), device, app, title, site=site, category=cat, score=score,
                      source="test", dedupe_key=f"{device}{app}{title}{h0}{d}", **kw)


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


@pytest.fixture
def demo_conn(tmp_path, monkeypatch):
    generate = demo.generate
    monkeypatch.setattr(demo, "generate", lambda days, seed: generate(days, seed, end=DAY))
    path, _, _ = demo.write(tmp_path / "demo.db", days=30, seed=3)
    return db.connect(path)


def build(conn, cfg=CFG, now=NOW):
    s = snapshot.build_snapshot(conn, cfg, now)
    json.dumps(s, allow_nan=False)
    return s


def test_snapshot_shape(demo_conn):
    db.set_meta(demo_conn, "phone_last_sync", str(at(23)))
    db.insert_session(demo_conn, S(26.5, 27, app="kitty", open=True))
    s = build(demo_conn)
    assert set(s) == {"schema", "generated_at", "laptop_last_active", "phone_last_sync", "phone_covered_until",
                      "today", "days", "labels", "cards", "now", "installs", "phone_apps", "day_start_hour", "limits", "daily",
                      "focus", "work", "later"}
    assert s["schema"] == snapshot.SCHEMA == 1
    t = s["today"]
    assert set(t) == {"date", "total_s", "by_device", "short_form_s", "top", "categories",
                      "productive_s", "distracting_s", "unlocks"}
    assert t["date"] == DAY.isoformat()
    assert set(t["by_device"]) == {"laptop", "phone"}
    assert t["total_s"] > 0 and abs(sum(t["by_device"].values()) - t["total_s"]) <= 1
    assert 0 < len(t["top"]) <= 15
    assert all(set(r) == {"label", "device", "category", "seconds", "opens", "longest_s"} for r in t["top"])
    assert [r["seconds"] for r in t["top"]] == sorted((r["seconds"] for r in t["top"]), reverse=True)
    assert all(set(r) == {"category", "seconds"} for r in t["categories"])
    assert all(set(r) == {"date", "device", "category", "seconds"} for r in s["days"])
    assert {r["date"] for r in s["days"]} == {(DAY - timedelta(days=i)).isoformat() for i in range(30)}
    assert s["labels"]["com.instagram.android"] == {"label": "Instagram", "category": "Social/Distraction"}
    assert s["cards"] and all(set(c) == {"kind", "title", "text"} for c in s["cards"])
    assert set(s["now"]) == {"label", "category", "since"}
    for ts in (s["generated_at"], s["laptop_last_active"], s["phone_last_sync"], s["phone_covered_until"],
               s["now"]["since"]):
        assert type(ts) is int
    assert s["generated_at"] == int(NOW * 1000)
    assert s["phone_last_sync"] == int(at(23) * 1000)
    assert s["laptop_last_active"] == int(at(27) * 1000)


def test_empty_database(conn):
    s = build(conn)
    assert s["laptop_last_active"] is None and s["phone_last_sync"] is None and s["phone_covered_until"] is None
    assert s["today"] == {"date": DAY.isoformat(), "total_s": 0, "by_device": {"laptop": 0, "phone": 0},
                          "short_form_s": 0, "top": [], "categories": [],
                          "productive_s": 0, "distracting_s": 0, "unlocks": 0}
    assert s["days"] == [] and s["labels"] == {} and s["now"] is None and s["installs"] == []
    assert s["phone_apps"] == []
    assert s["focus"] is None
    assert s["work"] == {"last_productive": None, "streak_s": 0, "productive_today_s": 0}
    assert s["later"] == {"waiting": 0, "items": []}
    assert len(s["daily"]) == 14 and all(d["total_s"] == d["opens"] == d["unlocks"] == 0 for d in s["daily"])
    assert [c["title"] for c in s["cards"]] == ["No data yet"]


@pytest.mark.parametrize("device", ["laptop", "phone"])
def test_single_device(conn, device):
    db.upsert_sessions(conn, [S(10, 11, device, "com.whatsapp" if device == "phone" else "kitty")])
    s = build(conn)
    assert s["today"]["by_device"][device] == 3600 == s["today"]["total_s"]


def test_snapshot_has_no_titles(demo_conn):
    db.insert_session(demo_conn, S(20, 20.5, app="kitty", title="SECRET-TITLE-123"))
    s = build(demo_conn)
    out = json.dumps(s, ensure_ascii=False)
    assert "SECRET-TITLE-123" not in out
    labels = {r["id"]: data.label_for(r["device"], r["app_id"], r["title"], r["site"], CFG)
              for r in demo_conn.execute("SELECT * FROM sessions")}
    for r in demo_conn.execute("SELECT id, title FROM sessions"):
        if len(r["title"]) > len(labels[r["id"]]):
            assert r["title"] not in out


@pytest.mark.parametrize("app, title, site, secret", [
    # generic wrapper app whose title is not "something - App Name"
    ("electron", "SECRET diary entry", None, "SECRET"),
    ("electron", "SECRET plans — Notes", None, "SECRET"),
    ("electron", "SECRET - ", None, "SECRET"),
    # only the part after the last " - " is the app name
    ("electron", "SECRET - Notes", None, "SECRET"),
    # a lone file (or an unsaved buffer's first line) is not a project name
    ("com.microsoft.VSCode", "SECRET.txt - Visual Studio Code", None, "SECRET"),
    ("com.microsoft.VSCode", "● SECRET - Visual Studio Code - Insiders", None, "SECRET"),
    ("com.microsoft.VSCode", "Dear Bob - SECRET you are fired - Visual Studio Code", None, "SECRET"),
    # "sites" that are really a piece of a URL in the title
    ("firefox", "https://example.com?token=SECRET — Mozilla Firefox", "example.com?token=secret", "secret"),
    ("firefox", "https://SECRET:pw@example.com/ — Mozilla Firefox", "secret", "secret"),
])
def test_titles_cannot_leak_through_labels_cards_or_now(conn, app, title, site, secret):
    # long, repeated, distracting-and-productive blocks so that label-bearing cards fire
    sessions = [S(9, 11, app=app, title=title, site=site, d=DAY - timedelta(days=i)) for i in range(3)]
    sessions += [S(20, 21, app=app, title=title, site=site, score=-2, cat="Social/Distraction",
                   d=DAY - timedelta(days=i)) for i in range(3)]
    db.upsert_sessions(conn, sessions)
    db.insert_session(conn, S(26, 27, app=app, title=title, site=site, open=True))
    s = build(conn)
    assert s["now"] and s["today"]["top"] and len(s["cards"]) > 1
    assert secret.lower() not in json.dumps(s).lower()


@pytest.mark.parametrize("app, title, site, label", [
    ("electron", "Claude", None, "Claude"),                       # a configured app name
    ("electron", "chat - Obsidian", None, "Obsidian"),
    ("electron", "something private", None, "electron"),
    ("firefox", "x — Mozilla Firefox", "youtube.com/shorts", "youtube.com/shorts"),
    ("firefox", "x — Mozilla Firefox", "localhost", "localhost"),
    ("kitty", "~/Projects/lapse: vim", None, "Terminal (kitty)"),
])
def test_labels_that_are_kept(conn, app, title, site, label):
    db.insert_session(conn, S(10, 11, app=app, title=title, site=site))
    assert build(conn)["today"]["top"][0]["label"] == label


def test_project_names_and_title_shorts_survive_sanitising(conn):
    db.upsert_sessions(conn, [
        S(9, 11, app="com.microsoft.VSCode", title="main.py - lapse - Visual Studio Code"),
        S(11, 12, app="kitty", title="~/Projects/ocr-project: python SECRET.py"),
        S(20, 20.5, app="firefox", title="SECRET #shorts - YouTube", site="youtube.com", score=-1,
          cat="Entertainment"),
    ])
    s = build(conn)
    (card,) = [c for c in s["cards"] if c["title"] == "Projects"]
    assert "lapse" in card["text"] and "ocr-project" in card["text"]
    assert s["today"]["short_form_s"] == 1800
    assert "SECRET" not in json.dumps(s)


def test_goals_matching_on_titles_are_left_out(conn):
    db.upsert_sessions(conn, [S(10, 11, title="thesis", d=DAY - timedelta(days=i)) for i in range(7)])
    cfg = {**CFG, "goals": [{"name": "by title", "kind": "min", "minutes": 30, "match": {"title": "thesis"}},
                            {"name": "by label", "kind": "min", "minutes": 30, "match": {"label": "Terminal"}}]}
    titles = [c["title"] for c in build(conn, cfg)["cards"]]
    assert "Goal streak: by label" in titles
    assert not any("by title" in t for t in titles)


def test_snapshot_does_not_modify_the_database(demo_conn):
    before = [tuple(r) for r in demo_conn.execute("SELECT * FROM sessions ORDER BY id")]
    changes = demo_conn.total_changes
    build(demo_conn)
    assert demo_conn.total_changes == changes
    assert [tuple(r) for r in demo_conn.execute("SELECT * FROM sessions ORDER BY id")] == before


def test_snapshot_size(demo_conn):
    assert len(gzip.compress(json.dumps(build(demo_conn)).encode())) < 200_000


def test_snapshot_today_uses_logical_day(conn):
    db.upsert_sessions(conn, [S(26, 26.5)])                       # 02:00 on the 27th
    s = build(conn, {**CFG, "day_start_hour": 4}, at(26.75))
    assert s["today"]["date"] == DAY.isoformat() and s["today"]["total_s"] == 1800
    assert [r["date"] for r in s["days"]] == [DAY.isoformat()]
    s = build(conn, {**CFG, "day_start_hour": 0}, at(26.75))
    assert s["today"]["date"] == (DAY + timedelta(days=1)).isoformat()


def test_days_cover_only_the_last_30_logical_days(conn):
    db.upsert_sessions(conn, [S(10, 11, d=DAY - timedelta(days=i)) for i in (0, 29, 30)]
                       + [S(12, 13, "phone", "com.old.app", d=DAY - timedelta(days=30))])
    s = build(conn)
    assert [r["date"] for r in s["days"]] == [(DAY - timedelta(days=29)).isoformat(), DAY.isoformat()]
    assert s["labels"] == {}


def test_phone_covered_until_is_latest_session_end_or_event(conn):
    db.upsert_sessions(conn, [S(10, 11, "phone", "com.whatsapp")])
    assert build(conn)["phone_covered_until"] == int(at(11) * 1000)
    db.insert_phone_events(conn, [(at(12), "screen_off", "", "t")])
    assert build(conn)["phone_covered_until"] == int(at(12) * 1000)


def test_now_is_open_laptop_session(conn):
    db.upsert_sessions(conn, [S(25, 26), S(26, 26.5, "phone", "com.whatsapp", open=True)])
    assert build(conn)["now"] is None
    row = db.insert_session(conn, S(26.5, 27, app="com.microsoft.VSCode", title="a.py - p - Visual Studio Code",
                                    open=True))
    assert build(conn)["now"] == {"label": "VS Code", "category": "Work/Code", "since": int(at(26.5) * 1000)}
    conn.execute("UPDATE sessions SET afk=1, category=NULL, score=NULL WHERE id=?", (row,))
    assert build(conn)["now"] is None                              # away from the keyboard


def test_unreadable_phone_last_sync_is_null(conn):
    db.set_meta(conn, "phone_last_sync", "nan")
    assert build(conn)["phone_last_sync"] is None


def test_failing_insights_do_not_block_the_snapshot(conn, caplog):
    # a laptop session that only just opened on a new day currently makes engine.analyze raise
    db.upsert_sessions(conn, [S(10, 11, d=DAY - timedelta(days=1))])
    db.insert_session(conn, S(10, 10 + 1 / 3600, open=True))
    s = build(conn, now=at(10.001))
    assert s["now"]["label"] == "Terminal (kitty)" and s["days"]
    assert s["cards"] == []
    assert "insight cards" in caplog.text


IG = dict(device="phone", app="com.instagram.android", score=-2, cat="Social/Distraction")
M = 1 / 60


def test_today_productive_distracting_and_unlocks(conn):
    db.insert_session(conn, S(10, 11))                                   # kitty, +2
    db.insert_session(conn, S(12, 12.5, **IG))
    db.insert_phone_events(conn, [(at(9 + i), "unlock", "", "test") for i in range(3)]
                           + [(at(9, DAY - timedelta(days=1)), "unlock", "", "test")])
    t = build(conn)["today"]
    assert (t["productive_s"], t["distracting_s"], t["unlocks"]) == (3600, 1800, 3)


def test_opens_merge_short_gaps_and_split_on_other_apps(conn):
    for h0, h1, kw in [(10, 10 + 5 * M, IG), (10 + 5 * M + 10 / 3600, 10 + 10 * M, IG),
                       (10 + 10 * M, 10 + 12 * M, dict(IG, app="com.reddit.frontpage")),
                       (10 + 12 * M, 10 + 20 * M, IG)]:
        db.insert_session(conn, S(h0, h1, **kw))
    ig = next(r for r in build(conn)["today"]["top"] if r["label"] == "Instagram")
    assert (ig["opens"], ig["longest_s"]) == (2, 590)        # time in the app; the 10 s gap is not counted


def test_same_label_on_two_devices_counts_separately(conn):
    db.insert_session(conn, S(9, 9.5, app="electron", title="Claude"))
    for h in (10, 11):
        db.insert_session(conn, S(h, h + 0.1, device="phone", app="com.anthropic.claude"))
    rows = {r["device"]: r for r in build(conn)["today"]["top"] if r["label"] == "Claude"}
    assert (rows["laptop"]["opens"], rows["phone"]["opens"]) == (1, 2)


def test_installs_newest_first_capped(conn):
    pkg = "com.instagram.android"
    db.insert_phone_events(conn, [(at(12, DAY - timedelta(days=3)), "uninstall", pkg, "test"),
                                  (at(12, DAY - timedelta(days=1)), "install", pkg, "test"),
                                  (at(12, DAY - timedelta(days=40)), "uninstall", pkg, "test")])
    got = build(conn)["installs"]
    assert [(i["label"], i["kind"]) for i in got] == [("Instagram", "install"), ("Instagram", "uninstall")]
    assert got[0]["at"] == int(at(12, DAY - timedelta(days=1)) * 1000)


def test_phone_apps_lists_every_phone_package_with_its_score(conn):
    db.upsert_sessions(conn, [S(10, 11, **IG),
                              S(11, 12, "phone", "com.whatsapp", score=0, cat="Communication"),
                              S(12, 13, "phone", "com.unknown.thing", score=0, cat="Uncategorized"),
                              S(13, 14, "phone", "com.old.app", d=DAY - timedelta(days=30)),
                              S(14, 15)])                                   # laptop: not listed
    apps = build(conn)["phone_apps"]
    assert [a["package"] for a in apps] == ["com.instagram.android", "com.unknown.thing", "com.whatsapp"]
    ig = apps[0]
    assert ig == {"package": "com.instagram.android", "label": "Instagram", "score": -2}
    assert all(type(a["score"]) is int and -2 <= a["score"] <= 2 for a in apps)
    assert next(a for a in apps if a["package"] == "com.unknown.thing")["score"] == 0


def test_phone_apps_scores_match_the_categorizer(demo_conn):
    from timetrack.categories import Categorizer
    c = Categorizer()
    for a in build(demo_conn)["phone_apps"]:
        assert a["score"] == c.classify("phone", a["package"], "", None, CFG)[1]


def test_day_start_hour_is_published(conn):
    assert build(conn)["day_start_hour"] == CFG.get("day_start_hour", 4)
    assert build(conn, {**CFG, "day_start_hour": 0})["day_start_hour"] == 0


def test_limits_default_to_an_hour_of_distracting_time(conn):
    assert build(conn)["limits"] == {"distracting_s": 3600}
    # a user config.yaml with its own phone: section replaces the default one, key and all
    assert build(conn, {**CFG, "phone": {"names": {}}})["limits"] == {"distracting_s": 3600}


def test_limits_come_from_the_phone_config(conn):
    cfg = {**CFG, "phone": {**CFG["phone"], "daily_distracting_limit_min": 45}}
    assert build(conn, cfg)["limits"] == {"distracting_s": 2700}
    cfg = {**CFG, "phone": {**CFG["phone"], "daily_distracting_limit_min": None}}
    assert build(conn, cfg)["limits"] == {"distracting_s": None}       # turned off


def test_daily_covers_14_logical_days_with_distracting_opens_and_unlocks(conn):
    y = DAY - timedelta(days=1)
    db.upsert_sessions(conn, [S(10, 11), S(12, 12.5, **IG), S(13, 13.25, d=y, **IG),
                              S(14, 14 + 10 * M, d=y, **IG), S(14 + 10 * M, 14 + 20 * M, d=y, **dict(IG, app="com.reddit.frontpage")),
                              S(10, 11, d=DAY - timedelta(days=14))])          # outside the 14 days
    db.insert_phone_events(conn, [(at(9 + i), "unlock", "", "test") for i in range(3)]
                           + [(at(26), "unlock", "", "test"),                    # 02:00 next day: still DAY
                              (at(9, y), "unlock", "", "test")])
    daily = build(conn)["daily"]
    assert [d["date"] for d in daily] == [(DAY - timedelta(days=13 - i)).isoformat() for i in range(14)]
    assert all(set(d) == {"date", "total_s", "distracting_s", "unlocks", "opens"} for d in daily)
    today, yesterday = daily[-1], daily[-2]
    assert today == {"date": DAY.isoformat(), "total_s": 5400, "distracting_s": 1800, "unlocks": 4, "opens": 1}
    assert yesterday == {"date": y.isoformat(), "total_s": 2100, "distracting_s": 2100, "unlocks": 1, "opens": 3}
    assert daily[0]["total_s"] == 0


def test_daily_today_matches_today(demo_conn):
    s = build(demo_conn)
    t, d = s["today"], s["daily"][-1]
    assert (d["total_s"], d["distracting_s"], d["unlocks"]) == (t["total_s"], t["distracting_s"], t["unlocks"])
    if len(t["top"]) < snapshot.TOP:                   # top is capped, so only a short list sums to all opens
        assert d["opens"] == sum(r["opens"] for r in t["top"] if r["device"] == "phone")


# ---- focus / work / later ------------------------------------------------------------------
REDDIT = {"app": "firefox", "title": "r/all — Mozilla Firefox", "site": "reddit.com", "score": -2,
          "cat": "Social/Distraction"}
VSCODE = {"app": "com.microsoft.VSCode", "title": "a.py - lapse - Visual Studio Code"}


def focus_meta(conn, started, until=None, stopped=None):
    db.set_meta(conn, "focus_started", str(started))
    db.set_meta(conn, "focus_until", "" if until is None else str(until))
    if stopped is not None:
        db.set_meta(conn, "focus_stopped_at", str(stopped))


def test_focus_running_session_numbers_come_from_the_db(conn):
    db.upsert_sessions(conn, [
        S(9.5, 10.25, **VSCODE),                                    # half of it before the session
        S(10.25, 10.3, **REDDIT),                                   # 3 min
        S(10.3, 10.35, **{**REDDIT, "title": "r/python — Mozilla Firefox"}),   # same label: same slip
        S(10.35, 10.5, **VSCODE),
        S(10.5, 10.55, afk=True, score=None, cat=None),
        S(10.55, 10.6, **REDDIT),                                   # after AFK: a new slip
        S(10.6, 11.5, **VSCODE),                                    # runs past `now`
    ])
    focus_meta(conn, at(10), at(10.75))
    f = build(conn, now=at(10.7))["focus"]
    assert f == {"started": int(at(10) * 1000), "until": int(at(10.75) * 1000), "active": True,
                 "productive_s": 900 + 540 + 360, "distracted_s": 540, "slips": 2}


def test_focus_ended_session_is_kept_for_12_hours(conn):
    db.upsert_sessions(conn, [S(10, 11, **VSCODE)])
    focus_meta(conn, at(10), at(10.5))
    f = build(conn, now=at(12))["focus"]
    assert f["active"] is False and f["productive_s"] == 1800
    assert build(conn, now=at(22.4))["focus"] is not None
    assert build(conn, now=at(22.6))["focus"] is None


def test_focus_stopped_early_reports_the_stop_time(conn):
    db.upsert_sessions(conn, [S(10, 11, **VSCODE)])
    focus_meta(conn, at(10), None, stopped=at(10.25))
    f = build(conn, now=at(12))["focus"]
    assert f["until"] == int(at(10.25) * 1000) and f["active"] is False and f["productive_s"] == 900


def test_focus_null_without_a_start_or_with_a_stale_stop(conn):
    db.set_meta(conn, "focus_until", str(at(26)))                   # an old CLI session: no start recorded
    assert build(conn, now=at(25))["focus"] is None
    focus_meta(conn, at(20), None, stopped=at(19))                  # stop from before this session
    assert build(conn, now=at(21))["focus"] is None


def test_focus_has_no_titles(conn):
    db.upsert_sessions(conn, [S(10, 10.5, app="firefox", title="SECRET — Mozilla Firefox", site=None, score=-2)])
    focus_meta(conn, at(10), at(11))
    s = build(conn, now=at(10.6))
    assert s["focus"]["slips"] == 1 and "SECRET" not in json.dumps(s)


def test_work_last_productive_and_streak(conn):
    db.upsert_sessions(conn, [
        S(8, 9, **VSCODE),                                          # too long ago: not in the run
        S(9.5, 10, **VSCODE),
        S(10, 10.05, **REDDIT),                                     # 3 min of distraction: run goes on
        S(10.05, 10.5, app="kitty", title="~/Projects/lapse: vim"),
        S(11, 11.2, "phone", "com.coursera.android", score=1, cat="Learning"),
    ])
    w = build(conn, now=at(10.55))["work"]
    assert w["last_productive"] == {"label": "Terminal (kitty)", "at": int(at(10.5) * 1000)}
    assert w["streak_s"] == 1800 + 1620
    assert build(conn, now=at(10.6))["work"]["streak_s"] == 0      # ended 6 min ago
    assert build(conn, now=at(12))["work"]["productive_today_s"] == 3600 + 1800 + 1620 + 720


def test_work_last_productive_is_null_when_nothing_in_30_days(conn):
    db.upsert_sessions(conn, [S(10, 10.5, **VSCODE)])
    w = build(conn, now=at(10.5) + 31 * 86400)["work"]
    assert w["last_productive"] is None and w["streak_s"] == 0


def test_work_streak_counts_an_open_session_up_to_now(conn):
    db.insert_session(conn, S(10, 11, **VSCODE, open=True))
    w = build(conn, now=at(10.5))["work"]
    assert w["streak_s"] == 1800 and w["last_productive"]["at"] == int(at(10.5) * 1000)
    assert w["last_productive"]["label"] == "VS Code"


def test_later_lists_undone_items_newest_first_capped_and_cut(conn):
    for i in range(25):
        db.add_later(conn, f"item {i}", at(9) + i)
    db.add_later(conn, "x" * 600, at(10))
    done = db.add_later(conn, "done", at(11))
    db.later_done(conn, done, at(12))
    later = build(conn)["later"]
    assert later["waiting"] == 26 and len(later["items"]) == 20
    assert later["items"][0]["text"] == "x" * 500
    assert later["items"][1] == {"id": 25, "text": "item 24", "added": int((at(9) + 24) * 1000)}


def test_cards_are_reused_for_ten_minutes_then_rebuilt(conn, monkeypatch):
    # the insight cards read the whole week and cost most of the snapshot's time: they change slowly
    db.upsert_sessions(conn, [S(10, 11), S(11, 12, app="firefox", site="reddit.com", score=-2, cat="Social/Distraction")])
    calls = []
    real = snapshot.engine.analyze
    monkeypatch.setattr(snapshot.engine, "analyze", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    first = build(conn, now=at(12))["cards"]
    assert len(calls) == 1
    assert build(conn, now=at(12.1))["cards"] == first      # six minutes later
    assert len(calls) == 1
    build(conn, now=at(12.2))                                # twelve minutes later
    assert len(calls) == 2


def test_cards_cache_is_not_shared_between_databases(conn, tmp_path, monkeypatch):
    other = db.connect(tmp_path / "other.db")
    for c in (conn, other):
        db.upsert_sessions(c, [S(10, 11)])
    calls = []
    real = snapshot.engine.analyze
    monkeypatch.setattr(snapshot.engine, "analyze", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    build(conn, now=at(12))
    build(other, now=at(12))
    assert len(calls) == 2


def test_failed_cards_are_not_kept(conn, monkeypatch):
    db.upsert_sessions(conn, [S(10, 11)])
    monkeypatch.setattr(snapshot.engine, "analyze", lambda *a, **k: (_ for _ in ()).throw(KeyError("x")))
    assert build(conn, now=at(12))["cards"] == []
    monkeypatch.undo()
    assert build(conn, now=at(12.01))["cards"] != []          # tried again straight away
