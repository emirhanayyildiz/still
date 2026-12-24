"""The summary the laptop encrypts and the phone app displays (snapshot schema 1).

It carries labels only (app names, sites, categories, projects), never window
titles. Rather than filtering the finished text, everything is computed from a
private in-memory copy of the data whose titles and sites have already been
reduced to those labels, so no insight card can quote what was never loaded.
"""

from __future__ import annotations

import logging
import math
import re
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Any

from .. import config as cfgmod
from .. import db, sites
from ..categories import UNCATEGORIZED, Categorizer
from ..insights import data, engine

log = logging.getLogger(__name__)

SCHEMA = 1
DAYS = 30
CARD_DAYS = 7
DAILY_DAYS = 14                     # this week and last, for the phone's trend
TOP = 15

_HOST = re.compile(r"(?:localhost|[\w-]+(?:\.[\w-]+)+)(?:/shorts|/reels?)?")
_PROJECT = re.compile(r"[\w.-]{1,40}")


def _safe_site(site: str | None, cfg: dict) -> str | None:
    """The site if it looks like a host or is named by a rule, not some other piece of a title."""
    if site and (_HOST.fullmatch(site) or site in {r["site"] for r in cfg.get("site_rules", [])}):
        return site
    return None


def _app_name_title(title: str, cfg: dict) -> str:
    """For wrapper apps (Electron) whose title names the real app: keep only that name."""
    parts = title.split(" - ")
    if len(parts) > 1:
        return parts[-1].strip()
    known = {*cfg.get("app_names", {}).values(), *cfg.get("phone", {}).get("names", {}).values()}
    return title if title in known else ""


def _project_title(app_id: str, title: str) -> str:
    """A made-up editor/terminal title that carries the project name and nothing else."""
    project = sites.project_for(app_id, title)
    if not project or not _PROJECT.fullmatch(project):
        return ""
    editor = title.strip().removeprefix("● ")
    if sites._EDITOR_SUFFIX.search(editor) and " - " not in sites._EDITOR_SUFFIX.sub("", editor):
        return ""      # no folder in the title: that is a file name, or an unsaved buffer's text
    for safe in (f"_ - {project} - Zed", f"~/Projects/{project}"):
        if sites.project_for(app_id, safe) == project:
            return safe
    return ""


def _safe_title(device: str, app_id: str, title: str, site: str | None, cfg: dict) -> str:
    if device != "laptop":
        return ""
    if site:
        return "#shorts" if sites._SHORT_TITLE.search(title) else ""    # keeps short-form detection
    if app_id in cfg.get("generic_app_ids", []):
        return _app_name_title(title, cfg)
    return _project_title(app_id, title)


def _label_only_copy(conn: sqlite3.Connection, since: float, until: float, cfg: dict) -> sqlite3.Connection:
    """The window's sessions and events in memory, with titles and sites made safe to publish."""
    out = sqlite3.connect(":memory:")
    out.row_factory = sqlite3.Row
    out.executescript(db.SCHEMA)

    def copy(table: str, rows: list[dict]) -> None:
        if rows:
            cols = list(rows[0])
            out.executemany(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join(':' + c for c in cols)})",
                            rows)

    sessions = [dict(r) for r in conn.execute(
        "SELECT * FROM sessions WHERE (end_ts > ? AND start_ts < ?) OR open = 1", (since, until))]
    for s in sessions:
        site = _safe_site(s["site"], cfg)
        s["title"] = _safe_title(s["device"], s["app_id"], s["title"], site, cfg)
        s["site"] = site
    copy("sessions", sessions)
    # installs and uninstalls are read over all history (delete-and-reinstall cards)
    copy("phone_events", [dict(r) for r in conn.execute(
        "SELECT * FROM phone_events WHERE (ts >= ? AND ts < ?) OR kind IN ('install', 'uninstall')",
        (since, until))])
    return out


def _ms(ts: float | str | None) -> int | None:
    try:
        value = float(ts)
    except (TypeError, ValueError):
        return None
    return round(value * 1000) if math.isfinite(value) else None


def _scalar(conn: sqlite3.Connection, sql: str) -> Any:
    return conn.execute(sql).fetchone()[0]


RUN_GAP_S = 30
INSTALL_DAYS = 30
INSTALLS = 5


def _runs(df) -> dict[tuple[str, str], list[float]]:
    """Run lengths per (label, device): back-to-back sessions of one label, gaps <= 30 s.

    Another label in between ends the run, so reel -> feed inside one app stays one open,
    while leaving and coming back is two.
    """
    out: dict[tuple[str, str], list[float]] = {}
    for device, g in df.sort_values("start_ts").groupby("device"):
        label = end = None
        for row in g.itertuples():
            key = (str(row.label), str(device))
            if row.label == label and row.start_ts - end <= RUN_GAP_S:
                out[key][-1] += row.dur
                end = max(end, row.end_ts)
                continue
            out.setdefault(key, []).append(row.dur)
            label, end = row.label, row.end_ts
    return out


def _today(conn: sqlite3.Connection, day, cfg: dict) -> dict:
    bounds = data.day_bounds(day, cfg)
    df = data.load(conn, *bounds, cfg=cfg)
    top, categories = [], []
    if not df.empty:
        runs = _runs(df)
        for (label, device), g in df.groupby(["label", "device"]):
            r = runs.get((str(label), str(device)), [])
            top.append({"label": str(label), "device": str(device),
                        "category": str(g.groupby("category")["dur"].sum().idxmax()),
                        "seconds": round(float(g["dur"].sum())),
                        "opens": len(r), "longest_s": round(float(max(r, default=0)))})
        categories = [{"category": str(c), "seconds": round(float(v))}
                      for c, v in df.groupby("category")["dur"].sum().items()]
    by_seconds = lambda r: -r["seconds"]
    return {
        "date": day.isoformat(),
        "total_s": round(float(df["dur"].sum())),
        "by_device": {d: round(float(df.loc[df["device"] == d, "dur"].sum())) for d in ("laptop", "phone")},
        "short_form_s": round(float(engine.short_form(df)["dur"].sum())),
        "top": sorted(top, key=by_seconds)[:TOP],
        "categories": sorted(categories, key=by_seconds),
        "productive_s": round(float(df.loc[df["score"] > 0, "dur"].sum())),
        "distracting_s": round(float(df.loc[df["score"] < 0, "dur"].sum())),
        "unlocks": len(data.load_phone_events(conn, *bounds, kind="unlock")),
    }


def _installs(conn: sqlite3.Connection, now: float, cfg: dict) -> list[dict]:
    """Recent installs/uninstalls of the watched apps, newest first."""
    rows = conn.execute("SELECT ts, kind, package FROM phone_events WHERE kind IN ('install', 'uninstall') "
                        "AND ts >= ? AND ts <= ? ORDER BY ts DESC LIMIT ?",
                        (now - INSTALL_DAYS * 86400, now, INSTALLS))
    return [{"label": sites.label_for("phone", pkg, "", None, cfg), "kind": kind, "at": _ms(ts)}
            for ts, kind, pkg in rows]


def _days(conn: sqlite3.Connection, first, last, cfg: dict) -> list[dict]:
    df = data.load(conn, *data.period_bounds(first, last, cfg), cfg=cfg)
    if df.empty:
        return []
    return [{"date": day.isoformat(), "device": str(device), "category": str(category),
             "seconds": round(float(seconds))}
            for (day, device, category), seconds in df.groupby(["day", "device", "category"])["dur"].sum().items()]


def _daily(conn: sqlite3.Connection, first, last, cfg: dict) -> list[dict]:
    """Per logical day: total, distracting time, phone unlocks and phone opens; every day listed."""
    start, end = data.period_bounds(first, last, cfg)
    df = data.load(conn, start, end, cfg=cfg)
    out = {(first + timedelta(days=i)).isoformat(): {"total_s": 0, "distracting_s": 0, "unlocks": 0, "opens": 0}
           for i in range((last - first).days + 1)}
    for day, g in df.groupby("day"):
        row = out.get(day.isoformat())
        if row is None:
            continue
        row["total_s"] = round(float(g["dur"].sum()))
        row["distracting_s"] = round(float(g.loc[g["score"] < 0, "dur"].sum()))
        row["opens"] = sum(len(r) for (_, device), r in _runs(g).items() if device == "phone")
    tz = data.local_tz()
    for (ts,) in conn.execute("SELECT ts FROM phone_events WHERE kind = 'unlock' AND ts >= ? AND ts < ?",
                              (start.timestamp(), end.timestamp())):
        row = out.get(data.logical_day(datetime.fromtimestamp(ts, tz), cfg).isoformat())
        if row is not None:
            row["unlocks"] += 1
    return [{"date": d, **v} for d, v in out.items()]


def _labels(conn: sqlite3.Connection, since: float, until: float, cfg: dict) -> dict:
    """Names and categories for recent phone apps, so the app can label its own live numbers."""
    categorizer = Categorizer()
    rows = conn.execute("SELECT DISTINCT app_id FROM sessions WHERE device = 'phone' AND end_ts > ? "
                        "AND start_ts < ? ORDER BY app_id", (since, until))
    return {app: {"label": sites.label_for("phone", app, "", None, cfg),
                  "category": categorizer.classify("phone", app, "", None, cfg)[0]}
            for (app,) in rows}


def _phone_apps(conn: sqlite3.Connection, since: float, until: float, cfg: dict) -> list[dict]:
    """Every phone package in the window with its category score (-2..2, uncategorized 0).

    The phone scores its own live numbers with these, e.g. distracting time while the laptop is off.
    """
    categorizer = Categorizer()
    rows = conn.execute("SELECT DISTINCT app_id FROM sessions WHERE device = 'phone' AND end_ts > ? "
                        "AND start_ts < ? ORDER BY app_id", (since, until))
    return [{"package": app, "label": sites.label_for("phone", app, "", None, cfg),
             "score": int(categorizer.classify("phone", app, "", None, cfg)[1])}
            for (app,) in rows]


DISTRACTING_LIMIT_MIN = 60


def _limits(cfg: dict) -> dict:
    """Daily lines the phone marks on Today and notifies about; null turns one off."""
    phone = cfg.get("phone") or {}
    minutes = phone.get("daily_distracting_limit_min", DISTRACTING_LIMIT_MIN)
    return {"distracting_s": None if minutes is None else round(float(minutes) * 60)}


CARDS_TTL_S = 600                   # the cards read a whole week: rebuilt at most this often
_cards_cache: dict = {}             # one entry: (database, first, last) -> (built at, cards)


def _cards_cached(main: sqlite3.Connection, safe: sqlite3.Connection, first, last, cfg: dict, now: float) -> list[dict]:
    """Most of a snapshot's time is the insight cards, and they change slowly, so a phone that asks
    again within [CARDS_TTL_S] gets the last ones. Cards that failed to build are not kept."""
    key = (main.execute("PRAGMA database_list").fetchone()[2], str(first), str(last))
    hit = _cards_cache.get(key)
    if hit is not None and 0 <= now - hit[0] < CARDS_TTL_S:
        return hit[1]
    cards = _cards(safe, first, last, cfg)
    _cards_cache.clear()
    if cards:
        _cards_cache[key] = (now, cards)
    return cards


def _cards(conn: sqlite3.Connection, first, last, cfg: dict) -> list[dict]:
    start, end = (t.timestamp() for t in data.period_bounds(first, last, cfg))
    if not conn.execute("SELECT 1 FROM sessions WHERE afk = 0 AND end_ts > ? AND start_ts < ?",
                        (start, end)).fetchone():
        # engine.analyze raises on a window with no sessions at all
        return [{"kind": "info", "title": "No data yet", "text": "Nothing recorded in the last 7 days."}]
    # the copy has no titles, so goals that match on them would report wrong numbers
    goals = [g for g in cfg.get("goals", []) if not {"title", "page"} & set(g.get("match", {}))]
    try:
        analysis = engine.analyze(conn, first, last, {**cfg, "goals": goals})
    except Exception:
        # e.g. KeyError when a day holds only sessions of a few seconds; the totals still matter
        log.exception("could not build insight cards; publishing the snapshot without them")
        return []
    return [{"kind": c.kind, "title": c.title, "text": c.text} for c in analysis.cards]


def _now(conn: sqlite3.Connection, cfg: dict) -> dict | None:
    row = conn.execute("SELECT * FROM sessions WHERE open = 1 AND device = 'laptop' "
                       "ORDER BY start_ts DESC LIMIT 1").fetchone()
    if row is None or row["afk"]:
        return None
    return {"label": sites.label_for("laptop", row["app_id"], row["title"], row["site"], cfg),
            "category": row["category"] or UNCATEGORIZED,
            "since": _ms(row["start_ts"])}


FOCUS_KEEP_S = 12 * 3600
STREAK_GAP_S = 5 * 60
LATER_ITEMS = 20
LATER_TEXT = 500


def _meta_float(conn: sqlite3.Connection, key: str) -> float | None:
    try:
        value = float(db.get_meta(conn, key) or "")
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _focus(conn: sqlite3.Connection, safe: sqlite3.Connection, now: float, cfg: dict) -> dict | None:
    """The running focus session, or the last one if it ended under 12 h ago; numbers from the DB.

    The relay service runs apart from the collector, so nothing here comes from collector memory:
    a stopped session is found from `focus_stopped_at`, and its numbers from the laptop sessions.
    """
    started, until = _meta_float(conn, "focus_started"), _meta_float(conn, "focus_until")
    if started is None:
        return None
    if until is None:
        until = _meta_float(conn, "focus_stopped_at")
        if until is None or until < started:
            return None
    active = until > now
    if not active and now - until > FOCUS_KEEP_S:
        return None
    hi = min(now, until)
    productive = distracted = 0.0
    slips = 0
    prev: str | None = None             # label of the distracting app we were in, if any
    for r in safe.execute("SELECT * FROM sessions WHERE device = 'laptop' AND end_ts > ? AND start_ts < ? "
                          "ORDER BY start_ts", (started, hi)):
        dur = max(0.0, min(r["end_ts"], hi) - max(r["start_ts"], started))
        score = r["score"] or 0
        if r["afk"] or score >= 0:
            prev = None
            if not r["afk"] and score > 0:
                productive += dur
            continue
        distracted += dur
        label = sites.label_for("laptop", r["app_id"], r["title"], r["site"], cfg)
        if label != prev:
            slips += 1
        prev = label
    return {"started": _ms(started), "until": _ms(until), "active": active,
            "productive_s": round(productive), "distracted_s": round(distracted), "slips": slips}


LAST_PRODUCTIVE_DAYS = 30          # "last productive in" looks back this far, then it is null


def _work(safe: sqlite3.Connection, now: float, today: dict, cfg: dict) -> dict:
    """What the laptop was last productive in, the current productive run, and today's total."""
    # newest first and read lazily: the streak stops at the first gap, so old history is never loaded
    rows = safe.execute("SELECT * FROM sessions WHERE device = 'laptop' AND afk = 0 AND score > 0 "
                        "AND start_ts < ? AND end_ts > ? ORDER BY end_ts DESC",
                        (now, now - LAST_PRODUCTIVE_DAYS * 86400))
    last = None
    streak = 0.0
    r = rows.fetchone()
    if r is not None:
        last = {"label": sites.label_for("laptop", r["app_id"], r["title"], r["site"], cfg),
                "at": _ms(min(r["end_ts"], now))}
        if now - min(r["end_ts"], now) <= STREAK_GAP_S:
            first = r["start_ts"]
            while r is not None:
                end = min(r["end_ts"], now)
                if first - end > STREAK_GAP_S:
                    break
                streak += max(0.0, end - r["start_ts"])
                first = min(first, r["start_ts"])
                r = rows.fetchone()
    return {"last_productive": last, "streak_s": round(streak), "productive_today_s": today["productive_s"]}


def _later(conn: sqlite3.Connection) -> dict:
    return {"waiting": db.later_count(conn),
            "items": [{"id": r["id"], "text": r["text"][:LATER_TEXT], "added": _ms(r["added_at"])}
                      for r in db.later_waiting(conn, LATER_ITEMS)]}


def build_snapshot(conn: sqlite3.Connection, cfg: dict | None = None, now: float | None = None) -> dict:
    """Schema-1 summary as of `now` (epoch seconds). Timestamps in it are epoch milliseconds."""
    cfg = cfg or cfgmod.config()
    now = time.time() if now is None else now
    today = data.logical_day(datetime.fromtimestamp(now, data.local_tz()), cfg)
    first = today - timedelta(days=DAYS - 1)
    since, until = (t.timestamp() for t in data.period_bounds(first, today, cfg))
    safe = _label_only_copy(conn, since, until, cfg)
    try:
        covered = [t for t in (_scalar(conn, "SELECT MAX(end_ts) FROM sessions WHERE device = 'phone'"),
                               _scalar(conn, "SELECT MAX(ts) FROM phone_events")) if t is not None]
        today_summary = _today(safe, today, cfg)
        return {
            "schema": SCHEMA,
            "generated_at": _ms(now),
            "laptop_last_active": _ms(_scalar(
                conn, "SELECT MAX(end_ts) FROM sessions WHERE device = 'laptop' AND afk = 0")),
            "phone_last_sync": _ms(db.get_meta(conn, "phone_last_sync")),
            "phone_covered_until": _ms(max(covered, default=None)),
            "today": today_summary,
            "days": _days(safe, first, today, cfg),
            "labels": _labels(safe, since, until, cfg),
            "cards": _cards_cached(conn, safe, today - timedelta(days=CARD_DAYS - 1), today, cfg, now),
            "now": _now(safe, cfg),
            "installs": _installs(safe, now, cfg),
            "phone_apps": _phone_apps(safe, since, until, cfg),
            "day_start_hour": data.day_start_hour(cfg),
            "limits": _limits(cfg),
            "daily": _daily(safe, today - timedelta(days=DAILY_DAYS - 1), today, cfg),
            "focus": _focus(conn, safe, now, cfg),
            "work": _work(safe, now, today_summary, cfg),
            "later": _later(conn),
        }
    finally:
        safe.close()
