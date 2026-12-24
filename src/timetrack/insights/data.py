"""Load sessions into pandas, in local time, with the configured day boundary."""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .. import config as cfgmod
from ..sites import clean_title, is_short_form, label_for, project_for

COLUMNS = ["id", "start", "end", "dur", "device", "app_id", "title", "page", "site", "category",
           "score", "afk", "detail", "label", "source", "day", "hour", "weekday", "short_form", "project"]


@cache
def local_tz() -> ZoneInfo:
    name = os.environ.get("TZ")
    if not name:
        try:
            name = str(Path("/etc/localtime").resolve()).split("zoneinfo/", 1)[1]
        except (IndexError, OSError):
            name = "UTC"
    return ZoneInfo(name)


def day_start_hour(cfg: dict | None = None) -> int:
    return int((cfg or cfgmod.config()).get("day_start_hour", 4))


def logical_day(dt: datetime, cfg: dict | None = None) -> date:
    return (dt - timedelta(hours=day_start_hour(cfg))).date()


def day_bounds(d: date, cfg: dict | None = None) -> tuple[datetime, datetime]:
    start = datetime(d.year, d.month, d.day, day_start_hour(cfg), tzinfo=local_tz())
    return start, start + timedelta(days=1)


def today(cfg: dict | None = None) -> date:
    return logical_day(datetime.now(local_tz()), cfg)


def period_bounds(first: date, last: date, cfg: dict | None = None) -> tuple[datetime, datetime]:
    return day_bounds(first, cfg)[0], day_bounds(last, cfg)[1]


def load(conn: sqlite3.Connection, start: datetime, end: datetime, *, include_afk: bool = False,
         device: str | None = None, cfg: dict | None = None) -> pd.DataFrame:
    """Sessions overlapping [start, end), clipped to it. `dur` is in seconds."""
    cfg = cfg or cfgmod.config()
    s_ts, e_ts = start.timestamp(), end.timestamp()
    sql = "SELECT * FROM sessions WHERE end_ts > ? AND start_ts < ?"
    args: list = [s_ts, e_ts]
    if not include_afk:
        sql += " AND afk = 0"
    if device:
        sql += " AND device = ?"
        args.append(device)
    df = pd.read_sql_query(sql + " ORDER BY start_ts", conn, params=args)
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)
    df["start_ts"] = df["start_ts"].clip(lower=s_ts)
    df["end_ts"] = df["end_ts"].clip(upper=e_ts)
    df = df[df["end_ts"] > df["start_ts"]].copy()
    tz = local_tz()
    df["start"] = pd.to_datetime(df["start_ts"], unit="s", utc=True).dt.tz_convert(tz)
    df["end"] = pd.to_datetime(df["end_ts"], unit="s", utc=True).dt.tz_convert(tz)
    df["dur"] = df["end_ts"] - df["start_ts"]
    df["category"] = df["category"].fillna("Uncategorized")
    df["score"] = df["score"].fillna(0).astype(int)
    df["afk"] = df["afk"].astype(bool)
    df["page"] = [clean_title(t) if d == "laptop" else t for t, d in zip(df["title"], df["device"])]
    df["label"] = [label_for(d, a, t, s if isinstance(s, str) else None, cfg)
                   for d, a, t, s in zip(df["device"], df["app_id"], df["title"], df["site"])]
    df["project"] = [project_for(a, t) if d == "laptop" else None
                     for a, t, d in zip(df["app_id"], df["title"], df["device"])]
    sf_pkgs = set(cfg.get("phone", {}).get("short_form_packages") or [])
    df["short_form"] = [(dev == "phone" and a in sf_pkgs)
                        or is_short_form(s if isinstance(s, str) else None, t, d if isinstance(d, str) else None)
                        for s, t, d, a, dev in zip(df["site"], df["title"], df["detail"], df["app_id"], df["device"])]
    shifted = df["start"] - pd.Timedelta(hours=day_start_hour(cfg))
    df["day"] = shifted.dt.date
    df["hour"] = df["start"].dt.hour
    df["weekday"] = df["start"].dt.day_of_week
    return df[COLUMNS + ["start_ts", "end_ts"]].reset_index(drop=True)


def load_phone_events(conn: sqlite3.Connection, start: datetime, end: datetime,
                      kind: str | None = None) -> pd.DataFrame:
    sql = "SELECT ts, kind, package FROM phone_events WHERE ts >= ? AND ts < ?"
    args: list = [start.timestamp(), end.timestamp()]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    df = pd.read_sql_query(sql + " ORDER BY ts", conn, params=args)
    df["time"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert(local_tz())
    df["day"] = (df["time"] - pd.Timedelta(hours=day_start_hour())).dt.date
    return df


def explode_hours(df: pd.DataFrame) -> pd.DataFrame:
    """Split sessions at clock-hour boundaries so per-hour sums are exact."""
    if df.empty:
        return df.assign(hour_start=pd.Series(dtype="datetime64[ns]"))
    rows = []
    for r in df.itertuples(index=False):
        s, e = r.start, r.end
        while s < e:
            nxt = min(e, s.floor("h") + pd.Timedelta(hours=1))
            d = r._asdict()
            d.update(start=s, end=nxt, dur=(nxt - s).total_seconds(), hour=s.hour,
                     hour_start=s.floor("h"))
            rows.append(d)
            s = nxt
    out = pd.DataFrame(rows)
    shifted = out["start"] - pd.Timedelta(hours=day_start_hour())
    out["day"] = shifted.dt.date
    out["weekday"] = out["start"].dt.day_of_week
    return out
