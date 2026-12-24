"""Store phone sessions/events from dumpsys or aw-android into the DB."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .. import config as cfgmod
from .. import db
from ..categories import Categorizer
from ..sites import label_for
from . import adb, aw_import, dumpsys


@dataclass
class Result:
    new: int = 0
    updated: int = 0
    events: int = 0
    first: float | None = None
    last: float | None = None
    device: str = ""


def _store(conn: sqlite3.Connection, sessions: list[db.Session], events: list[tuple],
           cfg: dict, names: dict[str, str] | None = None) -> Result:
    cat = Categorizer()
    ignore = set(cfg.get("phone", {}).get("ignore", []))
    if names:   # names seen in an aw-android export fill gaps in the config
        cfg = {**cfg, "phone": {**cfg.get("phone", {}),
                                "names": {**names, **cfg.get("phone", {}).get("names", {})}}}
    keep = []
    for s in sessions:
        if s.app_id in ignore:
            continue
        s.title = label_for("phone", s.app_id, "", None, cfg)
        s.category, s.score = cat.classify("phone", s.app_id, s.title, None, cfg)
        keep.append(s)
    new, updated = db.upsert_sessions(conn, keep)
    n_ev = db.insert_phone_events(conn, events)
    times = [s.start_ts for s in keep] + [e[0] for e in events]
    return Result(new, updated, n_ev, min(times, default=None), max(times, default=None))


def sync_adb(conn: sqlite3.Connection, cfg: dict | None = None, save_raw: Path | None = None) -> Result:
    cfg = cfg or cfgmod.config()
    pcfg = cfg.get("phone", {})
    serial = adb.connect(pcfg.get("adb_serial", ""))
    text, now = adb.dump_usagestats(serial)
    if save_raw:
        save_raw.write_text(text)
    events = dumpsys.parse_events(text)
    sessions = dumpsys.build_sessions(events, now=now, ignore=pcfg.get("ignore", []))
    res = _store(conn, sessions, dumpsys.phone_events(events), cfg)
    watch = pcfg.get("track_installs") or []
    if watch:
        res.events += record_installs(conn, adb.installed(serial, watch), now)
    res.device = f"{serial} ({adb.model(serial)})"
    db.set_meta(conn, "phone_last_sync", str(now))
    return res


def import_dump(conn: sqlite3.Connection, path: Path, cfg: dict | None = None) -> Result:
    """Import a saved `dumpsys usagestats` text file."""
    cfg = cfg or cfgmod.config()
    events = dumpsys.parse_events(Path(path).read_text(errors="replace"))
    sessions = dumpsys.build_sessions(events, ignore=cfg.get("phone", {}).get("ignore", []))
    return _store(conn, sessions, dumpsys.phone_events(events), cfg)


def import_aw(conn: sqlite3.Connection, path: Path, cfg: dict | None = None) -> Result:
    cfg = cfg or cfgmod.config()
    sessions, events, names = aw_import.load(path)
    return _store(conn, sessions, events, cfg, names)


def record_installs(conn: sqlite3.Connection, state: dict[str, str | None], now: float) -> int:
    """Turn the installed/absent snapshot into install/uninstall events.

    An install is stamped with Android's firstInstallTime. An uninstall is only
    seen as "was there at the last sync, gone now", so it is stamped with the
    sync time (accurate to the sync interval).
    """
    from datetime import datetime
    events = []
    for pkg, when in state.items():
        key = f"installed:{pkg}"
        was = db.get_meta(conn, key)
        if when is None:
            if was == "1":
                events.append((now, "uninstall", pkg, "adb"))
            db.set_meta(conn, key, "0")
        else:
            if when:
                events.append((datetime.strptime(when, "%Y-%m-%d %H:%M:%S").timestamp(), "install", pkg, "adb"))
            db.set_meta(conn, key, "1")
    return db.insert_phone_events(conn, events)

