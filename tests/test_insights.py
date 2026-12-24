"""Insight calculations on small synthetic datasets with hand-checked answers."""

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from timetrack import config as cfgmod
from timetrack import db
from timetrack.insights import data, engine, metrics

CFG = cfgmod.config()
TZ = data.local_tz()
DAY = date(2026, 10, 26)            # a Monday


def at(h: float, d: date = DAY) -> float:
    return (datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(hours=h)).timestamp()


def S(h0, h1, device="laptop", app="kitty", title="t", score=2, cat="Work/Code", site=None, d=DAY):
    return db.Session(at(h0, d), at(h1, d), device, app, title, site=site, category=cat, score=score,
                      source="test", dedupe_key=f"{device}{app}{h0}{d}")


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def load(conn, first=DAY, last=DAY):
    return data.load(conn, *data.period_bounds(first, last, CFG), cfg=CFG)


def test_day_boundary_puts_1am_on_previous_day(conn):
    db.upsert_sessions(conn, [S(24 + 1, 24 + 1.5, "phone", "com.instagram.android", score=-2, cat="Social/Distraction")])
    df = load(conn)
    assert len(df) == 1 and df.iloc[0]["day"] == DAY


def test_productivity_score_and_totals():
    df = pd.DataFrame({"dur": [3600, 3600], "score": [2, -2], "device": ["laptop", "phone"]})
    t = metrics.totals(df)
    assert t["score"] == 50 and t["productive"] == 3600 and t["phone"] == 3600
    assert metrics.productivity_score(df.iloc[:1]) == 100


def test_top_change_vs_previous_period(conn):
    db.upsert_sessions(conn, [S(10, 11, app="firefox", title="Instagram — Mozilla Firefox", site="instagram.com",
                                score=-2, cat="Social/Distraction", d=DAY - timedelta(days=1)),
                              S(10, 12, app="firefox", title="Instagram — Mozilla Firefox", site="instagram.com",
                                score=-2, cat="Social/Distraction")])
    cur, prev = load(conn), load(conn, DAY - timedelta(days=1), DAY - timedelta(days=1))
    top = metrics.top(cur, "label", prev)
    assert top.iloc[0]["label"] == "instagram.com" and top.iloc[0]["change"] == pytest.approx(1.0)


def test_deep_work_allows_short_blips_and_breaks_on_long_ones(conn):
    db.upsert_sessions(conn, [
        S(9, 9.5),                                                      # 30 min work
        S(9.5, 9.5 + 40 / 3600, app="firefox", title="WhatsApp", score=0, cat="Communication"),  # 40 s blip
        S(9.5 + 40 / 3600, 10),                                         # ~30 min more
        S(10, 10.25, app="firefox", title="reddit", score=-2, cat="Social/Distraction"),  # 15 min: breaks
        S(10.25, 10.5),                                                 # 15 min: too short alone
    ])
    blocks = engine.deep_work(load(conn), CFG)
    assert len(blocks) == 1
    assert blocks.iloc[0]["minutes"] == pytest.approx(60, abs=0.1)
    assert blocks.iloc[0]["productive_min"] == pytest.approx(60 - 40 / 60, abs=0.1)


def test_phone_scrolling_breaks_deep_work(conn):
    db.upsert_sessions(conn, [S(9, 9.6), S(9.3, 9.4, "phone", "com.instagram.android", score=-2,
                                           cat="Social/Distraction")])
    blocks = engine.deep_work(load(conn), CFG)
    assert all(b.minutes < 25 or b.start_ts >= at(9.4) for b in blocks.itertuples())


def test_doomscroll_merges_distracting_apps_and_ignores_long_video(conn):
    db.upsert_sessions(conn, [
        S(23, 23.3, "phone", "com.instagram.android", score=-2, cat="Social/Distraction"),
        S(23.3 + 30 / 3600, 23.5, "phone", "com.reddit.frontpage", score=-2, cat="Social/Distraction"),
        S(20, 21, app="firefox", title="Movie - YouTube", site="youtube.com", score=-1, cat="Entertainment"),
    ])
    ds = engine.doomscroll(load(conn), CFG)
    assert len(ds) == 1
    assert ds.iloc[0]["minutes"] == pytest.approx(30, abs=0.1) and ds.iloc[0]["main"] == "Instagram"


def test_late_night_counts_after_11pm_until_day_start(conn):
    db.upsert_sessions(conn, [S(22.5, 24.5, "phone", "com.instagram.android", score=-2, cat="Social/Distraction")])
    ln = engine.late_night(load(conn), CFG)
    assert ln.iloc[0]["distracting_min"] == pytest.approx(90)


def test_heatmap_is_average_minutes_per_weekday(conn):
    days = [DAY + timedelta(days=i) for i in range(14)]          # two Mondays
    db.upsert_sessions(conn, [S(23, 23.5, "phone", "com.instagram.android", score=-2,
                                cat="Social/Distraction", d=days[0])])
    df = load(conn, days[0], days[-1])
    grid = engine.heatmap(df)
    assert grid.loc["Mon", 23] == pytest.approx(30)
    assert grid.values.sum() == pytest.approx(30)


def test_context_switching_ignores_alt_tab_passthrough(conn):
    db.upsert_sessions(conn, [S(9, 9.1), S(9.1, 9.1 + 1 / 3600, app="firefox", title="x"),
                              S(9.1 + 1 / 3600, 9.2), S(9.2, 9.3, app="firefox", title="GitHub — Mozilla Firefox")])
    sw = engine.context_switching(load(conn))
    assert sw.iloc[0]["switches"] == 1


def test_first_app_after_pickup_and_pickups(conn):
    db.upsert_sessions(conn, [S(10, 10.1, "phone", "com.instagram.android", score=-2, cat="Social/Distraction"),
                              S(12, 12.1, "phone", "com.whatsapp", score=0, cat="Communication"),
                              S(15, 15.1, "phone", "com.instagram.android", score=-2, cat="Social/Distraction")])
    db.insert_phone_events(conn, [(at(h) - 3, "unlock", "", "t") for h in (10, 12, 15)])
    df = load(conn)
    ev = data.load_phone_events(conn, *data.period_bounds(DAY, DAY, CFG))
    assert engine.first_app_after_pickup(ev, df).to_dict() == {"Instagram": 2, "WhatsApp": 1}
    assert engine.pickups(ev, df, DAY, DAY).iloc[0]["pickups"] == 3


def test_triggers_find_preceding_activity(conn):
    sessions = []
    for i in range(3):
        h = 9 + i
        sessions += [S(h, h + 0.3, app="kitty", title=f"build {i}"),
                     S(h + 0.3, h + 0.5, app="firefox", title="reddit", site="reddit.com", score=-2,
                       cat="Social/Distraction")]
    db.upsert_sessions(conn, sessions)
    tr = engine.triggers(load(conn))
    assert tr.iloc[0]["before"] == "Terminal (kitty)" and tr.iloc[0]["count"] == 3


def test_goal_streaks(conn):
    days = [DAY + timedelta(days=i) for i in range(5)]
    # Instagram 20 min on days 0,1 then 50 min, then 10 min on days 3,4 -> current streak 2, best 2
    for i, mins in enumerate([20, 20, 50, 10, 10]):
        db.upsert_sessions(conn, [S(20, 20 + mins / 60, "phone", "com.instagram.android", score=-2,
                                    cat="Social/Distraction", d=days[i])])
    df = load(conn, days[0], days[-1])
    cfg = {**CFG, "goals": [{"name": "ig", "kind": "max", "minutes": 30, "match": {"label": "(?i)instagram"}}]}
    (g,) = engine.goals(df, data.load_phone_events(conn, *data.period_bounds(days[0], days[-1])),
                        engine.deep_work(df, cfg), days[0], days[-1], cfg)
    assert g["met"] == [True, True, False, True, True]
    assert (g["streak"], g["best"]) == (2, 2)


def test_analyze_produces_cards_and_suggestions_on_demo_data(tmp_path):
    from timetrack.demo import write
    path, _, _ = write(tmp_path / "demo.db", days=21, seed=3)
    conn = db.connect(path)
    last = data.today(CFG)
    a = engine.analyze(conn, last - timedelta(days=6), last, CFG)
    kinds = {c.kind for c in a.cards}
    assert {"win", "warn", "info"} <= kinds
    assert 1 <= len(a.suggestions) <= 3
    assert not a.blocks.empty and not a.doom.empty
    assert a.heat.values.sum() > 0


def test_llm_prompt_contains_numbers_and_refuses_remote_host(tmp_path):
    from timetrack.demo import write
    from timetrack.insights import llm
    path, _, _ = write(tmp_path / "demo.db", days=7, seed=1)
    last = data.today(CFG)
    a = engine.analyze(db.connect(path), last - timedelta(days=6), last, CFG)
    prompt = llm.build_prompt(a)
    assert "productivity score" in prompt and "Instagram" in prompt
    out = llm.summarize(a, {"ollama": {"url": "http://example.com:11434"}})
    assert "refusing" in out


def test_short_form_counts_shorts_and_reels_on_both_devices(conn):
    db.upsert_sessions(conn, [
        S(20, 20.25, app="firefox", title="[youtube.com/shorts] x — Mozilla Firefox", site="youtube.com/shorts",
          score=-2, cat="Social/Distraction"),
        S(21, 21.5, "phone", "com.instagram.android", score=-2, cat="Social/Distraction"),
        S(22, 22.5, app="firefox", title="Lecture - YouTube", site="youtube.com", score=1, cat="Learning"),
    ])
    conn.execute("UPDATE sessions SET detail='ReelViewerActivity' WHERE app_id='com.instagram.android'")
    df = load(conn)
    assert engine.short_form(df)["dur"].sum() == pytest.approx(15 * 60 + 30 * 60)
    cfg = {**CFG, "goals": [{"name": "sf", "kind": "max", "minutes": 10, "match": {"short_form": "True"}}]}
    (g,) = engine.goals(df, data.load_phone_events(conn, *data.period_bounds(DAY, DAY)), engine.deep_work(df, cfg),
                        DAY, DAY, cfg)
    assert g["values"] == [pytest.approx(45)] and g["met"] == [False]


def test_late_night_effect_compares_next_day_deep_work(conn):
    sessions = []
    for i in range(8):
        d = DAY + timedelta(days=i)
        late = i % 2 == 0
        sessions.append(S(23, 25.5 if late else 23.5, "phone", "com.instagram.android", score=-2,
                          cat="Social/Distraction", d=d))
        # next morning: short focus after late nights, long after early ones
        prev_late = (i - 1) % 2 == 0
        sessions.append(S(9, 9.5 if prev_late else 11, d=d))
    db.upsert_sessions(conn, sessions)
    df = load(conn, DAY, DAY + timedelta(days=7))
    bd = engine.deep_work_daily(engine.deep_work(df, CFG), DAY, DAY + timedelta(days=7))
    r = engine.late_night_effect(df, bd, cfg=CFG)
    assert r and r["late_nights"] >= 3 and r["early_nights"] >= 3
    assert r["late_dw_h"] == pytest.approx(0.5) and r["early_dw_h"] == pytest.approx(2.0)
