"""The insights engine: "where am I wasting time?"

Everything here is a pure function of session/event DataFrames (data.load /
data.load_phone_events) plus config, so it is testable on synthetic data.
`analyze()` bundles it all, and `cards()` turns the numbers into plain-English
insight cards with concrete suggestions.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pandas as pd

from .. import config as cfgmod
from . import data, metrics
from .metrics import fmt_dur

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---------------------------------------------------------------- helpers
def stretches(df: pd.DataFrame, key: str = "label", max_gap: float = 5.0,
              min_len: float = 3.0) -> pd.DataFrame:
    """Merge consecutive sessions with the same `key` (gap <= max_gap) into stretches.

    Stretches shorter than `min_len` (alt-tab pass-throughs) are dropped first,
    so they neither count as switches nor split a stretch.
    """
    cols = ["start", "end", "start_ts", "end_ts", "dur", key, "category", "score", "device"]
    if df.empty:
        return pd.DataFrame(columns=cols + ["gap_before"])
    d = df.sort_values("start_ts")
    d = d[d["dur"] >= min_len]
    rows: list[dict] = []
    for r in d.itertuples(index=False):
        k = getattr(r, key)
        if rows and rows[-1][key] == k and rows[-1]["device"] == r.device and r.start_ts - rows[-1]["end_ts"] <= max_gap:
            last = rows[-1]
            last["end"], last["end_ts"] = r.end, max(last["end_ts"], r.end_ts)
            last["dur"] += r.dur
        else:
            rows.append({"start": r.start, "end": r.end, "start_ts": r.start_ts, "end_ts": r.end_ts,
                         "dur": r.dur, key: k, "category": r.category, "score": r.score, "device": r.device})
    out = pd.DataFrame(rows)
    out["gap_before"] = out["start_ts"] - out["end_ts"].shift(1)
    return out


def _streaks(met: list[bool]) -> tuple[int, int]:
    """(current streak ending at the last day, best streak)."""
    best = cur = 0
    for m in met:
        cur = cur + 1 if m else 0
        best = max(best, cur)
    return cur, best


def _hour_band(h: int, width: int = 1) -> str:
    def fmt(x: int) -> str:
        x %= 24
        return f"{12 if x % 12 == 0 else x % 12}{'am' if x < 12 else 'pm'}"
    return f"{fmt(h)}–{fmt(h + width)}"


def short_form(df: pd.DataFrame) -> pd.DataFrame:
    """Shorts/Reels sessions (see sites.is_short_form)."""
    if df.empty or "short_form" not in df:
        return df.iloc[0:0]
    return df[df["short_form"].astype(bool)]


# ---------------------------------------------------------------- trends
def trends(df: pd.DataFrame, first: date, last: date) -> pd.DataFrame:
    """Daily totals (hours) for every day in range, with 7-day rolling averages."""
    days = pd.DataFrame({"day": pd.date_range(first, last, freq="D")})
    d = days.merge(metrics.daily(df), on="day", how="left").fillna(0.0)
    for c in ("total_h", "productive_h", "distracting_h", "score", "phone_h", "laptop_h"):
        d[f"{c}_7d"] = d[c].rolling(7, min_periods=1).mean()
    return d


def period_compare(cur: pd.DataFrame, prev: pd.DataFrame, n_days: int) -> dict[str, dict[str, float]]:
    """Per-day averages for this period vs the previous one."""
    a, b = metrics.totals(cur), metrics.totals(prev)
    out = {}
    for k in a:
        div = 1 if k == "score" else n_days
        out[k] = {"cur": a[k] / div, "prev": b[k] / div,
                  "change": (a[k] - b[k]) / b[k] if b[k] else None}
    return out


# ---------------------------------------------------------------- heatmap
def heatmap(df: pd.DataFrame, which: str = "distracting") -> pd.DataFrame:
    """Weekday × hour, average minutes per day (rows Mon..Sun, cols 0..23)."""
    sel = {"distracting": df["score"] < 0, "productive": df["score"] > 0,
           "all": df["score"] == df["score"]}[which] if not df.empty else []
    hours = data.explode_hours(df[sel]) if len(df) else df
    grid = pd.DataFrame(0.0, index=WEEKDAYS, columns=range(24))
    if hours.empty:
        return grid
    span = pd.date_range(min(df["start"]).date(), max(df["end"]).date(), freq="D")
    n_weekdays = pd.Series(span.day_of_week).value_counts()
    agg = hours.groupby(["weekday", "hour"])["dur"].sum() / 60
    for (wd, h), mins in agg.items():
        grid.iat[wd, h] = mins / max(1, n_weekdays.get(wd, 1))
    return grid


def worst_window(grid: pd.DataFrame, width: int = 2) -> tuple[int, float, list[str]]:
    """Hour band (start hour) with the most distraction, and the weekdays it's worst on."""
    by_hour = grid.sum(axis=0)
    circ = pd.concat([by_hour, by_hour.iloc[:width - 1]]).rolling(width).sum().iloc[width - 1:]
    circ.index = range(len(circ))
    h = int(circ.idxmax()) if circ.max() > 0 else 0
    cols = [(h + i) % 24 for i in range(width)]
    per_day = grid[cols].sum(axis=1)
    days = [d for d, v in per_day.items() if v >= 0.5 * per_day.max() and v > 5]
    return h, float(circ.max() / 7), days


# ---------------------------------------------------------------- switching / focus
def context_switching(df: pd.DataFrame) -> pd.DataFrame:
    """Per day on the laptop: switches, switches per active hour, median stretch minutes."""
    lap = df[df["device"] == "laptop"]
    rows = []
    for day, g in lap.groupby("day"):
        st = stretches(g)
        if st.empty:
            continue
        switches = int((st["gap_before"].fillna(1e9) <= 60).sum())
        hours = st["dur"].sum() / 3600
        rows.append({"day": day, "switches": switches, "active_h": hours,
                     "per_hour": switches / hours if hours else 0.0,
                     "median_stretch_min": st["dur"].median() / 60,
                     "longest_stretch_min": st["dur"].max() / 60})
    return pd.DataFrame(rows, columns=["day", "switches", "active_h", "per_hour",
                                       "median_stretch_min", "longest_stretch_min"])


def deep_work(df: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Uninterrupted productive blocks of at least min_minutes, anchored on the laptop.

    Short non-productive blips (<= max_interruption_seconds, e.g. a glance at
    chat) don't break a block but don't count toward it; anything longer, or a
    gap (AFK, lock, suspend) longer than that, ends it. Phone use counts as an
    interruption too, so scrolling Instagram next to an open editor is not deep work.
    """
    cfg = cfg or cfgmod.config()
    dw = cfg.get("deep_work", {})
    min_s = float(dw.get("min_minutes", 25)) * 60
    max_int = float(dw.get("max_interruption_seconds", 60))
    min_score = int(dw.get("min_score", 2))      # +1 (e.g. watching YouTube) is productive but not deep work
    seq = df[(df["device"] == "laptop") | (df["score"] <= 0)].sort_values("start_ts")
    blocks: list[dict] = []
    cur: dict | None = None

    def finish():
        if cur and cur["productive"] >= min_s:
            blocks.append(cur)

    for r in seq.itertuples(index=False):
        productive = r.score >= min_score and r.device == "laptop"
        gap = r.start_ts - cur["end_ts"] if cur else 0
        if cur and (gap > max_int or (not productive and r.dur > max_int)):
            resume = None
            if r.device == "phone" and r.start_ts < cur["end_ts"]:
                # Phone use inside a laptop session: cut the block at the pickup and
                # pick up again after it if the laptop session runs on.
                tail = cur["end_ts"] - r.start_ts
                cur["productive"] -= tail
                if cur["end_ts"] > r.end_ts:
                    resume = {"start": r.end, "start_ts": r.end_ts, "end": cur["end"], "end_ts": cur["end_ts"],
                              "productive": cur["end_ts"] - r.end_ts, "labels": dict(cur["labels"])}
                cur["end"], cur["end_ts"] = r.start, r.start_ts
            finish()
            cur = resume
            if r.device == "phone":
                continue
        if productive:
            if cur is None:
                cur = {"start": r.start, "start_ts": r.start_ts, "productive": 0.0, "labels": {}}
            cur["end"], cur["end_ts"] = r.end, r.end_ts
            cur["productive"] += r.dur
            cur["labels"][r.label] = cur["labels"].get(r.label, 0) + r.dur
        elif cur:
            cur["end"], cur["end_ts"] = r.end, r.end_ts
    finish()
    out = pd.DataFrame([{
        "start": b["start"], "end": b["end"], "start_ts": b["start_ts"], "end_ts": b["end_ts"],
        "minutes": (b["end_ts"] - b["start_ts"]) / 60, "productive_min": b["productive"] / 60,
        "main": max(b["labels"], key=b["labels"].get),
        "day": (b["start"] - pd.Timedelta(hours=data.day_start_hour(cfg))).date(),
    } for b in blocks], columns=["start", "end", "start_ts", "end_ts", "minutes", "productive_min", "main", "day"])
    return out


def deep_work_daily(blocks: pd.DataFrame, first: date, last: date) -> pd.DataFrame:
    days = pd.DataFrame({"day": [first + timedelta(days=i) for i in range((last - first).days + 1)]})
    if blocks.empty:
        return days.assign(blocks=0, hours=0.0, longest_min=0.0)
    g = blocks.groupby("day").agg(blocks=("minutes", "size"), hours=("minutes", lambda m: m.sum() / 60),
                                  longest_min=("minutes", "max")).reset_index()
    return days.merge(g, on="day", how="left").fillna({"blocks": 0, "hours": 0.0, "longest_min": 0.0})


def best_focus_window(blocks: pd.DataFrame, df: pd.DataFrame, width: int = 3) -> tuple[int, float] | None:
    """Start hour of the `width`-hour band with the most productive time (avg min/day)."""
    prod = df[(df["score"] > 0) & (df["device"] == "laptop")]
    if prod.empty:
        return None
    hours = data.explode_hours(prod)
    n_days = max(1, hours["day"].nunique())
    by_hour = hours.groupby("hour")["dur"].sum().reindex(range(24), fill_value=0) / 60 / n_days
    band = pd.concat([by_hour, by_hour.iloc[:width - 1]]).rolling(width).sum().iloc[width - 1:]
    band.index = range(len(band))
    return int(band.idxmax()), float(band.max())


# ---------------------------------------------------------------- doomscroll / phone
def doomscroll(df: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Continuous very-distracting stretches (gaps <= 60 s) of at least min_minutes.

    Only categories at or below doomscroll.max_score (default -2: social and
    short-form) count; watching one long video is not doomscrolling.
    """
    cfg = cfg or cfgmod.config()
    dc = cfg.get("doomscroll", {})
    min_s = float(dc.get("min_minutes", 20)) * 60
    dis = df[df["score"] <= int(dc.get("max_score", -2))].assign(bucket="distracting")
    rows = []
    for device, g in dis.groupby("device"):
        st = stretches(g, key="bucket", max_gap=60, min_len=0)
        for r in st[st["dur"] >= min_s].itertuples():
            inside = g[(g["start_ts"] >= r.start_ts) & (g["end_ts"] <= r.end_ts)]
            main = inside.groupby("label")["dur"].sum().idxmax()
            rows.append({"device": device, "start": r.start, "end": r.end,
                         "minutes": (r.end_ts - r.start_ts) / 60,
                         "main": main, "day": (r.start - pd.Timedelta(hours=data.day_start_hour(cfg))).date(),
                         "hour": r.start.hour})
    return pd.DataFrame(rows, columns=["device", "start", "end", "minutes", "main", "day", "hour"])


def late_night(df: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Per day: minutes active and distracting between late_night_start and day start."""
    cfg = cfg or cfgmod.config()
    start_h = int(cfg.get("doomscroll", {}).get("late_night_start", 23))
    end_h = data.day_start_hour(cfg)
    if df.empty:
        return pd.DataFrame(columns=["day", "minutes", "distracting_min", "top"])
    hours = data.explode_hours(df)
    h = hours["hour"]
    night = hours[(h >= start_h) | (h < end_h)] if start_h > end_h else hours[(h >= start_h) & (h < end_h)]
    rows = []
    for day, g in night.groupby("day"):
        dis = g[g["score"] < 0]
        rows.append({"day": day, "minutes": g["dur"].sum() / 60, "distracting_min": dis["dur"].sum() / 60,
                     "top": g.groupby("label")["dur"].sum().idxmax()})
    return pd.DataFrame(rows, columns=["day", "minutes", "distracting_min", "top"])


def pickups(events: pd.DataFrame, df: pd.DataFrame, first: date, last: date) -> pd.DataFrame:
    """Unlocks per day (screen-on as fallback for days without keyguard events)."""
    days = pd.DataFrame({"day": [first + timedelta(days=i) for i in range((last - first).days + 1)]})
    if events.empty:
        return days.assign(pickups=0, short_sessions=0)
    unl = events[events["kind"] == "unlock"].groupby("day").size()
    son = events[events["kind"] == "screen_on"].groupby("day").size()
    phone = df[df["device"] == "phone"]
    short = phone[phone["dur"] < 60].groupby("day").size()
    days["pickups"] = [int(unl.get(d, 0) or son.get(d, 0)) for d in days["day"]]
    days["short_sessions"] = [int(short.get(d, 0)) for d in days["day"]]
    return days


def first_app_after_pickup(events: pd.DataFrame, df: pd.DataFrame, within: float = 120) -> pd.Series:
    """How often each app is the first one opened after an unlock."""
    unl = events[events["kind"] == "unlock"]["ts"].to_numpy() if not events.empty else []
    phone = df[df["device"] == "phone"].sort_values("start_ts")
    if len(unl) == 0 or phone.empty:
        return pd.Series(dtype=int)
    starts = phone["start_ts"].to_numpy()
    labels = phone["label"].to_numpy()
    firsts = []
    for t in unl:
        i = starts.searchsorted(t)
        if i < len(starts) and starts[i] - t <= within:
            firsts.append(labels[i])
    return pd.Series(firsts).value_counts()


def phone_during_focus(blocks: pd.DataFrame, events: pd.DataFrame, df: pd.DataFrame) -> dict[str, float]:
    """Pickups and phone minutes that land inside laptop deep-work blocks or active laptop work."""
    res = {"pickups_in_deep_work": 0, "phone_min_in_deep_work": 0.0, "pickups_while_working": 0}
    if blocks.empty and df.empty:
        return res
    unl = events[events["kind"] == "unlock"]["ts"] if not events.empty else pd.Series(dtype=float)
    phone = df[df["device"] == "phone"]
    for b in blocks.itertuples():
        res["pickups_in_deep_work"] += int(((unl >= b.start_ts) & (unl < b.end_ts)).sum())
        ov = (phone["end_ts"].clip(upper=b.end_ts) - phone["start_ts"].clip(lower=b.start_ts)).clip(lower=0)
        res["phone_min_in_deep_work"] += float(ov.sum() / 60)
    work = df[(df["device"] == "laptop") & (df["score"] > 0)]
    if not work.empty and len(unl):
        s, e = work["start_ts"].to_numpy(), work["end_ts"].to_numpy()
        for t in unl:
            i = s.searchsorted(t, side="right") - 1
            if i >= 0 and t < e[i] + 60:   # laptop was in productive use (or within a minute)
                res["pickups_while_working"] += 1
    return res


# ---------------------------------------------------------------- triggers
def triggers(df: pd.DataFrame, within: float = 120, min_dur: float = 120) -> pd.DataFrame:
    """What you were doing right before each distracting stretch (any device)."""
    st = stretches(df.assign(dev_label=df["device"] + ":" + df["label"]) if not df.empty else df,
                   key="label", max_gap=5)
    if st.empty:
        return pd.DataFrame(columns=["before", "category", "count", "share"])
    st = st.sort_values("start_ts").reset_index(drop=True)
    befores = []
    for i in range(1, len(st)):
        r = st.iloc[i]
        if r["score"] < 0 and r["dur"] >= min_dur:
            prev = st.iloc[:i]
            prev = prev[(prev["end_ts"] >= r["start_ts"] - within) & (prev["score"] >= 0)]
            if not prev.empty:
                p = prev.iloc[-1]
                befores.append((p["label"], p["category"]))
    if not befores:
        return pd.DataFrame(columns=["before", "category", "count", "share"])
    b = pd.DataFrame(befores, columns=["before", "category"])
    out = b.value_counts().reset_index(name="count")
    out["share"] = out["count"] / out["count"].sum()
    return out


# ---------------------------------------------------------------- sleep proxy
def late_night_effect(df: pd.DataFrame, blocks_daily: pd.DataFrame, cutoff_hour: float = 0.5,
                      min_nights: int = 3, cfg: dict | None = None) -> dict | None:
    """Next-day deep work after late nights (last activity past cutoff) vs earlier nights.

    The last activity of each logical day is a rough bedtime proxy; this needs no
    sleep tracker. Returns None until there are min_nights of each kind.
    """
    if df.empty or blocks_daily.empty:
        return None
    start_h = data.day_start_hour(cfg)
    last = df.groupby("day")["end"].max()
    rows = []
    dw = dict(zip(blocks_daily["day"], blocks_daily["hours"]))
    for day, end in last.items():
        nxt = day + timedelta(days=1)
        if nxt not in dw:
            continue
        hours_after_midnight = (end.hour + end.minute / 60 - 24) if end.hour >= start_h else end.hour + end.minute / 60
        rows.append((hours_after_midnight >= cutoff_hour, dw[nxt], hours_after_midnight))
    late = [r[1] for r in rows if r[0]]
    early = [r[1] for r in rows if not r[0]]
    if len(late) < min_nights or len(early) < min_nights:
        return None
    return {"late_nights": len(late), "early_nights": len(early), "late_dw_h": sum(late) / len(late),
            "early_dw_h": sum(early) / len(early), "cutoff": cutoff_hour}


# ---------------------------------------------------------------- delete / reinstall cycles
def reinstall_cycles(conn: sqlite3.Connection, cfg: dict | None = None) -> pd.DataFrame:
    """Per app: installs, uninstalls and how long each deletion lasted (all history)."""
    from ..sites import label_for
    cfg = cfg or cfgmod.config()
    rows = conn.execute("SELECT ts, kind, package FROM phone_events WHERE kind IN ('install','uninstall') "
                        "ORDER BY ts").fetchall()
    out = []
    by_pkg: dict[str, list] = {}
    for ts, kind, pkg in rows:
        by_pkg.setdefault(pkg, []).append((ts, kind))
    for pkg, evs in by_pkg.items():
        gaps, last_un = [], None
        for ts, kind in evs:
            if kind == "uninstall":
                last_un = ts
            elif last_un is not None:
                gaps.append((ts - last_un) / 3600)
                last_un = None
        out.append({"app": label_for("phone", pkg, "", None, cfg), "installs": sum(k == "install" for _, k in evs),
                    "uninstalls": sum(k == "uninstall" for _, k in evs),
                    "median_gap_h": float(pd.Series(gaps).median()) if gaps else None,
                    "deleted_now": last_un is not None})
    return pd.DataFrame(out, columns=["app", "installs", "uninstalls", "median_gap_h", "deleted_now"])


# ---------------------------------------------------------------- projects / notifications
def projects(df: pd.DataFrame) -> pd.DataFrame:
    """Time per project (from editor/terminal titles), with its share of productive laptop time."""
    if df.empty or "project" not in df:
        return pd.DataFrame(columns=["project", "dur", "share", "days"])
    p = df[df["project"].notna()]
    if p.empty:
        return pd.DataFrame(columns=["project", "dur", "share", "days"])
    g = p.groupby("project").agg(dur=("dur", "sum"), days=("day", "nunique")).sort_values("dur", ascending=False)
    g["share"] = g["dur"] / df.loc[(df["device"] == "laptop") & (df["score"] > 0), "dur"].sum()
    return g.reset_index()


def notifications(events: pd.DataFrame, n_days: int, cfg: dict | None = None) -> pd.DataFrame:
    """Phone notifications per app (most interrupting first), per day."""
    from ..sites import label_for
    cfg = cfg or cfgmod.config()
    if events.empty:
        return pd.DataFrame(columns=["app", "count", "per_day"])
    system = set(cfg.get("phone", {}).get("ignore", [])) | {"android", "com.android.systemui",
                                                              "com.android.phone", "com.samsung.android.lool"}
    ev = events[(events["kind"] == "notification") & (events["package"] != "") & ~events["package"].isin(system)]
    if ev.empty:
        return pd.DataFrame(columns=["app", "count", "per_day"])
    c = ev["package"].map(lambda p: label_for("phone", p, "", None, cfg)).value_counts()
    return pd.DataFrame({"app": c.index, "count": c.values, "per_day": c.values / max(1, n_days)})


# ---------------------------------------------------------------- goals
def goals(df: pd.DataFrame, events: pd.DataFrame, blocks: pd.DataFrame, first: date, last: date,
          cfg: dict | None = None) -> list[dict[str, Any]]:
    """Daily adherence per configured goal, with streaks."""
    import re
    cfg = cfg or cfgmod.config()
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    pk = pickups(events, df, first, last).set_index("day")["pickups"] if days else {}
    dwd = deep_work_daily(blocks, first, last).set_index("day")["hours"]
    out = []
    for g in cfg.get("goals", []):
        metric = g.get("metric", "time")
        target = g.get("count", g.get("minutes"))
        if metric == "deep_work":
            vals = [float(dwd.get(d, 0.0)) * 60 for d in days]
        elif metric == "pickups":
            vals = [float(pk.get(d, 0)) for d in days]
        else:
            m = pd.Series(True, index=df.index)
            for k, rx in g.get("match", {}).items():
                m &= df[k].astype(str).str.contains(rx, regex=True, flags=re.IGNORECASE, na=False) \
                    if not rx.startswith("(?i)") else df[k].astype(str).str.contains(rx, regex=True, na=False)
            per_day = df[m].groupby("day")["dur"].sum() / 60
            vals = [float(per_day.get(d, 0.0)) for d in days]
        met = [v <= target if g["kind"] == "max" else v >= target for v in vals]
        cur, best = _streaks(met)
        out.append({"name": g["name"], "kind": g["kind"], "target": target, "metric": metric,
                    "unit": "count" if "count" in g else "min", "days": days, "values": vals, "met": met,
                    "streak": cur, "best": best, "hit_rate": sum(met) / len(met) if met else 0.0,
                    "last7": sum(met[-7:]), "today": vals[-1] if vals else 0.0})
    return out


def limit_usage(df: pd.DataFrame, cfg: dict | None = None) -> list[tuple[str, float, float]]:
    """(goal, minutes today, limit) for every time-based "max" goal; df is one day."""
    cfg = cfg or cfgmod.config()
    out = []
    for g in cfg.get("goals", []):
        if g.get("kind") != "max" or g.get("metric", "time") != "time" or "minutes" not in g:
            continue
        m = pd.Series(True, index=df.index)
        for k, rx in g.get("match", {}).items():
            m &= df[k].astype(str).str.contains(rx, regex=True, case=False, na=False)
        out.append((g["name"], float(df.loc[m, "dur"].sum() / 60), float(g["minutes"])))
    return out


# ---------------------------------------------------------------- bundle + cards
@dataclass
class Analysis:
    first: date
    last: date
    df: pd.DataFrame
    prev: pd.DataFrame
    events: pd.DataFrame
    trend: pd.DataFrame
    compare: dict
    top: pd.DataFrame
    top_categories: pd.DataFrame
    heat: pd.DataFrame
    switching: pd.DataFrame
    blocks: pd.DataFrame
    blocks_daily: pd.DataFrame
    doom: pd.DataFrame
    night: pd.DataFrame
    pickups: pd.DataFrame
    first_apps: pd.Series
    phone_focus: dict
    triggers: pd.DataFrame
    goals: list
    best_window: tuple | None
    prev_switching: pd.DataFrame
    projects: pd.DataFrame = field(default_factory=pd.DataFrame)
    sleep: dict | None = None
    reinstalls: pd.DataFrame = field(default_factory=pd.DataFrame)
    notifs: pd.DataFrame = field(default_factory=pd.DataFrame)
    cards: list = field(default_factory=list)
    suggestions: list = field(default_factory=list)

    @property
    def n_days(self) -> int:
        return (self.last - self.first).days + 1


def analyze(conn: sqlite3.Connection, first: date, last: date, cfg: dict | None = None,
            history_days: int = 0) -> Analysis:
    """Everything for [first, last]; the previous period of equal length is used for deltas.

    `history_days` extends the trend lines further back than the analysis period.
    """
    cfg = cfg or cfgmod.config()
    n = (last - first).days + 1
    pfirst, plast = first - timedelta(days=n), first - timedelta(days=1)
    df = data.load(conn, *data.period_bounds(first, last, cfg), cfg=cfg)
    prev = data.load(conn, *data.period_bounds(pfirst, plast, cfg), cfg=cfg)
    events = data.load_phone_events(conn, *data.period_bounds(first, last, cfg))
    tfirst = min(first, last - timedelta(days=history_days - 1)) if history_days else first
    tdf = df if tfirst == first else data.load(conn, *data.period_bounds(tfirst, last, cfg), cfg=cfg)
    blocks = deep_work(df, cfg)
    a = Analysis(
        first=first, last=last, df=df, prev=prev, events=events,
        trend=trends(tdf, tfirst, last),
        compare=period_compare(df, prev, n),
        top=metrics.top(df, "label", prev, n=None),
        top_categories=metrics.top(df, "category", prev, n=None),
        heat=heatmap(df), switching=context_switching(df), blocks=blocks,
        blocks_daily=deep_work_daily(blocks, first, last), doom=doomscroll(df, cfg),
        night=late_night(df, cfg), pickups=pickups(events, df, first, last),
        first_apps=first_app_after_pickup(events, df), phone_focus=phone_during_focus(blocks, events, df),
        triggers=triggers(df), goals=goals(df, events, blocks, first, last, cfg),
        best_window=best_focus_window(blocks, df), prev_switching=context_switching(prev),
        projects=projects(df), notifs=notifications(events, n, cfg),
        sleep=late_night_effect(df, deep_work_daily(blocks, first, last), cfg=cfg),
        reinstalls=reinstall_cycles(conn, cfg),
    )
    a.cards, a.suggestions = cards(a, cfg)
    return a


@dataclass
class Card:
    kind: str          # win | warn | info
    title: str
    text: str
    weight: float = 0  # ordering within a kind; bigger first
    tag: str = ""      # links a card to a suggestion


SUGGESTIONS = {
    "late_night": "Set a hard stop: a Digital Wellbeing bedtime mode / app timer for {top} from {start}, "
                  "and charge the phone outside the bedroom.",
    "slip_window": "Your slip window is {band}. Pre-commit something else for that slot (walk, reading, "
                   "a planned show) and turn on a Samsung Modes & Routines focus mode then.",
    "trigger": "{share:.0%} of distracting stretches start right after {before}. When you finish in {before}, "
               "take a 2-minute stand-up break instead of opening a feed.",
    "first_app": "{app} is the first app after {share:.0%} of unlocks. Move it off the home screen "
                 "(or into a folder on the last page) so opening it is a decision, not a reflex.",
    "pickups_focus": "You picked up the phone {n} times during deep-work blocks. Put it in another room or "
                     "on DND during focus blocks.",
    "fragmented": "Focus is fragmented ({per_hour:.0f} switches/hour, median stretch {median:.0f} min). "
                  "Batch chat/email to fixed times, e.g. :00 and :30.",
    "protect_window": "Your best focus window is {band}. Block it in your calendar for deep work and "
                      "schedule chores/meetings elsewhere.",
    "doomscroll": "{n} doomscroll sessions (≥{min} min) this period, longest {longest} on {main}. Use an app "
                  "timer on {main} so it interrupts you after 15 min.",
    "reinstall": "Deleting {app} hasn't stuck ({n} reinstalls, back after ~{gap}). Keep it installed but add "
                 "friction instead: a 15-min Digital Wellbeing app timer, log out after each use, or move it into "
                 "Secure Folder so opening it needs your PIN.",
    "notifications": "{app} sent {per_day:.0f} notifications a day. Mute its group chats or switch it to "
                     "'silent' in Android notification settings, so you open it when you choose.",
    "shorts": "Cut short-form ({mins} this period): in Firefox add uBlock Origin filters that hide Shorts "
              "(youtube.com/shorts, the Shorts shelf); on the phone set a 10-min Digital Wellbeing timer on "
              "Instagram and turn off YouTube watch history (removes the home feed and most Shorts). "
              "Watch long-form from search or subscriptions instead.",
}


def cards(a: Analysis, cfg: dict | None = None) -> tuple[list[Card], list[str]]:
    cfg = cfg or cfgmod.config()
    out: list[Card] = []
    sugg: dict[str, tuple[float, str]] = {}
    n = a.n_days
    if a.df.empty:
        return [Card("info", "No data yet", "Nothing recorded in this period. Is the collector running? "
                     "(`timetrack status`)")], []

    # --- wins first
    if not a.blocks.empty:
        longest = a.blocks.loc[a.blocks["minutes"].idxmax()]
        total_h = a.blocks["minutes"].sum() / 60
        out.append(Card("win", "Deep work",
                        f"{len(a.blocks)} deep-work blocks totalling {fmt_dur(total_h * 3600)} "
                        f"({fmt_dur(total_h * 3600 / n)}/day). Longest: {fmt_dur(longest.minutes * 60)} "
                        f"on {longest.start:%a} in {longest.main}.", total_h))
    sc = a.compare["score"]
    if sc["prev"]:
        delta = sc["cur"] - sc["prev"]
        kind = "win" if delta >= 2 else "warn" if delta <= -2 else "info"
        out.append(Card(kind, "Productivity score",
                        f"{sc['cur']:.0f}/100 vs {sc['prev']:.0f} the previous period ({delta:+.0f}).", abs(delta)))
    best_day = a.trend[a.trend["day"].dt.date >= a.first]
    best_day = best_day[best_day["total_h"] > 0.5]
    if len(best_day) >= 3:
        b = best_day.loc[best_day["productive_h"].idxmax()]
        out.append(Card("win", "Best day", f"{b.day:%A %d %b}: {fmt_dur(b.productive_h * 3600)} productive, "
                        f"score {b.score:.0f}.", 1))
    if a.best_window:
        h, mins = a.best_window
        band = _hour_band(h, 3)
        out.append(Card("info", "Best focus window",
                        f"Your best focus window is {band}: {fmt_dur(mins * 60)} productive per day on average.",
                        mins, "protect_window"))
        sugg["protect_window"] = (mins / 60, SUGGESTIONS["protect_window"].format(band=band))

    # --- time sinks
    dis = a.top[a.top["score"] < 0]
    if not dis.empty:
        t = dis.iloc[0]
        per_year_h = t.dur / n * 365 / 3600
        change = f", {t.change:+.0%} vs the previous period" if pd.notna(t.change) else ""
        out.append(Card("warn", "Biggest time sink",
                        f"{t.label}: {fmt_dur(t.dur)} ({fmt_dur(t.dur / n)}/day{change}). At this rate that's "
                        f"{per_year_h:.0f} h a year — about {per_year_h / 40:.1f} work-weeks.", t.dur / 3600))
        rising = dis[(dis["change"].notna()) & (dis["change"].astype(float) > 0.25) & (dis["dur"] > 30 * 60)]
        if not rising.empty and rising.iloc[0].label != t.label:
            r = rising.iloc[0]
            out.append(Card("warn", "Rising distraction",
                            f"{r.label} is up {r.change:+.0%} ({fmt_dur(r.prev)} → {fmt_dur(r.dur)}).", r.dur / 3600))
    total_dis = a.compare["distracting"]
    if total_dis["prev"]:
        ch = total_dis["change"] or 0
        kind = "win" if ch < -0.1 else "warn" if ch > 0.1 else "info"
        out.append(Card(kind, "Distracting time",
                        f"{fmt_dur(total_dis['cur'])}/day vs {fmt_dur(total_dis['prev'])}/day before ({ch:+.0%}).",
                        abs(ch) * 5))

    sf = short_form(a.df)
    sf_total = sf["dur"].sum()
    if sf_total >= 5 * 60:
        per_day = sf.groupby("day")["dur"].sum()
        by_dev = sf.groupby("device")["dur"].sum()
        where = ", ".join(f"{d} {fmt_dur(v)}" for d, v in by_dev.sort_values(ascending=False).items())
        prev_sf = short_form(a.prev)["dur"].sum()
        trend = f" ({(sf_total - prev_sf) / prev_sf:+.0%} vs before)" if prev_sf > 60 else ""
        out.append(Card("warn", "Short-form video",
                        f"{fmt_dur(sf_total)} of Shorts/Reels on {len(per_day)} of {n} days{trend} — {where}. "
                        f"That's {sf_total / n * 365 / 3600:.0f} h a year.", 100 + sf_total / 3600, "shorts"))
        sugg["shorts"] = (100 + sf_total / 3600, SUGGESTIONS["shorts"].format(mins=fmt_dur(sf_total)))
    elif short_form(a.prev)["dur"].sum() >= 5 * 60:
        out.append(Card("win", "Short-form video", f"Only {fmt_dur(sf_total)} of Shorts/Reels this period "
                        f"(was {fmt_dur(short_form(a.prev)['dur'].sum())}). Keep the streak going.", 10))

    # --- late night
    start_h = int(cfg.get("doomscroll", {}).get("late_night_start", 23))
    night = a.night[a.night["distracting_min"] >= 15]
    if not night.empty:
        top = night["top"].mode().iat[0]
        lost = night["distracting_min"].sum() * 60
        out.append(Card("warn", "Late nights",
                        f"You lost {fmt_dur(lost)} to distractions after {_hour_band(start_h)[:-4].split('–')[0]} "
                        f"on {len(night)} of {n} days, mostly {top}.", lost / 3600, "late_night"))
        sugg["late_night"] = (lost / 3600 + 1, SUGGESTIONS["late_night"].format(
            top=top, start=_hour_band(start_h - 1).split("–")[1]))

    if a.sleep:
        sl = a.sleep
        diff = sl["early_dw_h"] - sl["late_dw_h"]
        kind = "warn" if diff > 0.25 else "info"
        out.append(Card(kind, "Late nights vs next-day focus",
                        f"After the {sl['late_nights']} nights you were on a screen past 12:30am, next-day deep work "
                        f"averaged {fmt_dur(sl['late_dw_h'] * 3600)} vs {fmt_dur(sl['early_dw_h'] * 3600)} after "
                        f"earlier nights.", max(diff, 0) * 3, "late_night"))

    # --- slip window from heatmap
    h, per_day, wdays = worst_window(a.heat, 2)
    if per_day >= 10:
        band = _hour_band(h, 2)
        when = ", ".join(wdays) if 0 < len(wdays) < 7 else "most days"
        out.append(Card("warn", "When you slip", f"Distraction peaks {band} ({when}): "
                        f"{per_day:.0f} min/day in that window.", per_day / 60, "slip_window"))
        sugg["slip_window"] = (per_day / 60, SUGGESTIONS["slip_window"].format(band=band))

    # --- doomscrolling
    if not a.doom.empty:
        lg = a.doom.loc[a.doom["minutes"].idxmax()]
        mn = int(cfg.get("doomscroll", {}).get("min_minutes", 20))
        out.append(Card("warn", "Doomscrolling", f"{len(a.doom)} sessions of ≥{mn} min nonstop distraction; "
                        f"longest {fmt_dur(lg.minutes * 60)} on {lg.main} ({lg.device}, {lg.start:%a %H:%M}).",
                        a.doom["minutes"].sum() / 60, "doomscroll"))
        sugg["doomscroll"] = (a.doom["minutes"].sum() / 60, SUGGESTIONS["doomscroll"].format(
            n=len(a.doom), min=mn, longest=fmt_dur(lg.minutes * 60), main=lg.main))

    # --- triggers
    if not a.triggers.empty and a.triggers["count"].sum() >= 5:
        t = a.triggers.iloc[0]
        out.append(Card("info", "Distraction trigger",
                        f"{t.share:.0%} of distracting stretches started within 2 min of {t.before} "
                        f"({int(t['count'])} times).", t.share * 3, "trigger"))
        if t.share >= 0.2:
            sugg["trigger"] = (t.share * 3, SUGGESTIONS["trigger"].format(share=t.share, before=t.before))

    # --- phone
    pk = a.pickups[a.pickups["pickups"] > 0]
    if not pk.empty:
        avg = pk["pickups"].mean()
        out.append(Card("info", "Phone pickups", f"{avg:.0f} unlocks/day on average "
                        f"(max {pk['pickups'].max()} on {pd.Timestamp(pk.loc[pk['pickups'].idxmax(), 'day']):%a}).",
                        avg / 30))
    if len(a.first_apps) and a.first_apps.sum() >= 10:
        app, cnt = a.first_apps.index[0], int(a.first_apps.iloc[0])
        share = cnt / a.first_apps.sum()
        out.append(Card("info", "First app after unlock", f"{app} after {share:.0%} of unlocks.", share * 2, "first_app"))
        cat = a.df[a.df["label"] == app]["score"]
        if share >= 0.2 and not cat.empty and cat.iloc[0] < 0:
            sugg["first_app"] = (share * 4, SUGGESTIONS["first_app"].format(app=app, share=share))
    pf = a.phone_focus
    if pf["pickups_in_deep_work"]:
        out.append(Card("warn", "Phone during deep work",
                        f"{pf['pickups_in_deep_work']} pickups ({fmt_dur(pf['phone_min_in_deep_work'] * 60)}) "
                        f"landed inside deep-work blocks; {pf['pickups_while_working']} pickups while you were "
                        f"working on the laptop.", pf["pickups_in_deep_work"] / 5, "pickups_focus"))
        if pf["pickups_in_deep_work"] >= 3:
            sugg["pickups_focus"] = (pf["pickups_in_deep_work"] / 5,
                                     SUGGESTIONS["pickups_focus"].format(n=pf["pickups_in_deep_work"]))
    if not a.notifs.empty and a.notifs["count"].sum() >= 20:
        top_n = a.notifs.iloc[0]
        total = a.notifs["per_day"].sum()
        out.append(Card("info", "Notifications", f"{total:.0f} phone notifications a day; {top_n.app} sends "
                        f"{top_n.per_day:.0f}/day ({top_n['count'] / a.notifs['count'].sum():.0%}).", total / 100))
        if top_n.per_day >= 30:
            sugg["notifications"] = (top_n.per_day / 40, SUGGESTIONS["notifications"].format(
                app=top_n.app, per_day=top_n.per_day))
    for r in a.reinstalls.itertuples():
        if r.uninstalls >= 1 and r.installs >= 2:
            gap = fmt_dur(r.median_gap_h * 3600) if r.median_gap_h is not None else "a while"
            out.append(Card("warn", f"{r.app}: delete & reinstall", f"Uninstalled {r.uninstalls}×, reinstalled "
                            f"{r.installs - 1}× (back after a median {gap}).", 50 + r.installs, "reinstall"))
            sugg["reinstall"] = (50 + r.installs, SUGGESTIONS["reinstall"].format(app=r.app, n=r.installs - 1, gap=gap))
        elif r.deleted_now:
            out.append(Card("win", f"{r.app} is deleted", "Still uninstalled since the last sync. Nice.", 20))
    if not a.projects.empty:
        p = a.projects.iloc[0]
        others = ", ".join(f"{r.project} {fmt_dur(r.dur)}" for r in a.projects.iloc[1:4].itertuples())
        out.append(Card("info", "Projects", f"Most time went to {p.project} ({fmt_dur(p.dur)} on {p.days} day(s))"
                        + (f"; then {others}." if others else "."), 0.4))
    lap, ph = a.compare["laptop"]["cur"], a.compare["phone"]["cur"]
    if ph:
        out.append(Card("info", "Laptop vs phone", f"{fmt_dur(lap)}/day laptop, {fmt_dur(ph)}/day phone "
                        f"({ph / (lap + ph):.0%} of screen time on the phone).", 0.5))

    # --- switching
    if not a.switching.empty:
        sw = a.switching
        per_hour = (sw["switches"].sum() / sw["active_h"].sum()) if sw["active_h"].sum() else 0
        median = sw["median_stretch_min"].median()
        prev = a.prev_switching
        cmp = ""
        if not prev.empty and prev["active_h"].sum():
            pp = prev["switches"].sum() / prev["active_h"].sum()
            cmp = f" (was {pp:.0f})"
        out.append(Card("info", "Context switching", f"{per_hour:.0f} app switches per active hour{cmp}; "
                        f"median uninterrupted stretch {median:.1f} min.", per_hour / 30, "fragmented"))
        if per_hour >= 40 or median < 2:
            sugg["fragmented"] = (per_hour / 30, SUGGESTIONS["fragmented"].format(per_hour=per_hour, median=median))

    # --- goals
    for g in a.goals:
        if g["streak"] >= 3:
            out.append(Card("win", f"Goal streak: {g['name']}", f"{g['streak']} days in a row "
                            f"(best {g['best']}).", g["streak"] / 3))
        elif g["last7"] <= 3 and len(g["met"]) >= 7:
            out.append(Card("warn", f"Goal: {g['name']}", f"Met on {g['last7']} of the last 7 days.",
                            (7 - g["last7"]) / 3))

    order = {"win": 0, "warn": 1, "info": 2}
    out.sort(key=lambda c: (order[c.kind], -c.weight))
    ranked = [text for _, text in sorted(sugg.values(), key=lambda x: -x[0])][:3]
    return out, ranked
