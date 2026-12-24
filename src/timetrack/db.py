"""SQLite storage. Timestamps are Unix epoch seconds (UTC) as REAL."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY,
    start_ts    REAL    NOT NULL,
    end_ts      REAL    NOT NULL,
    device      TEXT    NOT NULL,              -- laptop | phone
    app_id      TEXT    NOT NULL,              -- niri app_id or Android package
    title       TEXT    NOT NULL DEFAULT '',
    site        TEXT,
    category    TEXT,
    score       INTEGER,
    afk         INTEGER NOT NULL DEFAULT 0,    -- 1 = idle or locked
    detail      TEXT,                          -- phone activity class, afk reason
    source      TEXT    NOT NULL,              -- niri | dumpsys | aw-android | demo
    open        INTEGER NOT NULL DEFAULT 0,    -- 1 while the collector still extends it
    dedupe_key  TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS sessions_start ON sessions (start_ts);
CREATE INDEX IF NOT EXISTS sessions_device_start ON sessions (device, start_ts);

CREATE TABLE IF NOT EXISTS phone_events (
    id       INTEGER PRIMARY KEY,
    ts       REAL NOT NULL,
    kind     TEXT NOT NULL,                    -- unlock | screen_on | screen_off | notification
    package  TEXT NOT NULL DEFAULT '',
    source   TEXT NOT NULL,
    UNIQUE (ts, kind, package)
);
CREATE INDEX IF NOT EXISTS phone_events_ts ON phone_events (ts);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS later (                -- "save for later" items, mostly from the phone
    id        INTEGER PRIMARY KEY,
    text      TEXT NOT NULL,
    added_at  REAL NOT NULL,
    done_at   REAL                                 -- NULL while still waiting
);
"""


@dataclass
class Session:
    start_ts: float
    end_ts: float
    device: str
    app_id: str
    title: str = ""
    site: str | None = None
    category: str | None = None
    score: int | None = None
    afk: bool = False
    detail: str | None = None
    source: str = "niri"
    open: bool = False
    dedupe_key: str | None = None
    id: int | None = field(default=None, compare=False)

    @property
    def duration(self) -> float:
        return self.end_ts - self.start_ts


def connect(path: Path | str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


_COLS = ("start_ts", "end_ts", "device", "app_id", "title", "site", "category", "score",
         "afk", "detail", "source", "open", "dedupe_key")


def _values(s: Session) -> tuple:
    return (s.start_ts, s.end_ts, s.device, s.app_id, s.title, s.site, s.category, s.score,
            int(s.afk), s.detail, s.source, int(s.open), s.dedupe_key)


def insert_session(conn: sqlite3.Connection, s: Session) -> int:
    cur = conn.execute(
        f"INSERT INTO sessions ({','.join(_COLS)}) VALUES ({','.join('?' * len(_COLS))})",
        _values(s),
    )
    conn.commit()
    return cur.lastrowid


def update_session_end(conn: sqlite3.Connection, row_id: int, end_ts: float, open_: bool) -> None:
    conn.execute("UPDATE sessions SET end_ts=?, open=? WHERE id=?", (end_ts, int(open_), row_id))
    conn.commit()


def upsert_sessions(conn: sqlite3.Connection, sessions: Iterable[Session]) -> tuple[int, int]:
    """Insert keyed sessions; on a repeated key keep the later end. Returns (new, updated).

    Phone sessions from a second source that overlap an existing session of the
    same app from another source are skipped, so importing both aw-android and
    dumpsys data does not double count.
    """
    new = updated = 0
    for s in sessions:
        row = conn.execute("SELECT id, end_ts FROM sessions WHERE dedupe_key=?", (s.dedupe_key,)).fetchone()
        if row:
            if s.end_ts > row["end_ts"] + 0.5:
                conn.execute("UPDATE sessions SET end_ts=? WHERE id=?", (s.end_ts, row["id"]))
                updated += 1
            continue
        if s.device == "phone":
            overlap = conn.execute(
                "SELECT 1 FROM sessions WHERE device='phone' AND app_id=? AND source<>? "
                "AND start_ts < ? AND end_ts > ? LIMIT 1",
                (s.app_id, s.source, s.end_ts, s.start_ts),
            ).fetchone()
            if overlap:
                continue
        conn.execute(
            f"INSERT INTO sessions ({','.join(_COLS)}) VALUES ({','.join('?' * len(_COLS))})",
            _values(s),
        )
        new += 1
    conn.commit()
    return new, updated


def insert_phone_events(conn: sqlite3.Connection, events: Iterable[tuple[float, str, str, str]]) -> int:
    """events: (ts, kind, package, source). Duplicates are ignored. Returns rows added."""
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO phone_events (ts, kind, package, source) VALUES (?,?,?,?)", events
    )
    conn.commit()
    return conn.total_changes - before


def close_dangling(conn: sqlite3.Connection, device: str = "laptop") -> int:
    """Sessions left open by a crash keep their last flushed end time."""
    cur = conn.execute("UPDATE sessions SET open=0 WHERE open=1 AND device=?", (device,))
    conn.commit()
    return cur.rowcount


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO meta (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, value))
    conn.commit()


def fetch_sessions(conn: sqlite3.Connection, start: float, end: float,
                   device: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM sessions WHERE end_ts > ? AND start_ts < ?"
    args: list = [start, end]
    if device:
        sql += " AND device=?"
        args.append(device)
    return conn.execute(sql + " ORDER BY start_ts", args).fetchall()


# ---- later --------------------------------------------------------------------
def add_later(conn: sqlite3.Connection, text: str, now: float) -> int:
    cur = conn.execute("INSERT INTO later (text, added_at) VALUES (?, ?)", (text, now))
    conn.commit()
    return cur.lastrowid


def later_done(conn: sqlite3.Connection, item_id: int, now: float) -> bool:
    """Mark one waiting item done; False if there is no such waiting item."""
    cur = conn.execute("UPDATE later SET done_at=? WHERE id=? AND done_at IS NULL", (now, item_id))
    conn.commit()
    return cur.rowcount > 0


def later_waiting(conn: sqlite3.Connection, limit: int | None = None) -> list[sqlite3.Row]:
    """Undone items, newest first."""
    sql = "SELECT * FROM later WHERE done_at IS NULL ORDER BY added_at DESC, id DESC"
    if limit is not None:
        return conn.execute(sql + " LIMIT ?", (limit,)).fetchall()
    return conn.execute(sql).fetchall()


def later_get(conn: sqlite3.Connection, item_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM later WHERE id=?", (item_id,)).fetchone()


def later_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM later WHERE done_at IS NULL").fetchone()[0]
