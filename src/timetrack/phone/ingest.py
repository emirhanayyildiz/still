"""Ingest one upload from the phone app, whichever transport brought it.

An upload is a JSON header line followed by `dumpsys usagestats` style event
lines (see protocol/README.md). A foreground session can span several uploads,
so each ingest returns the events of the still-open session as `carry`; passing
it to the next ingest lets that session be extended from its real start.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from .. import config as cfgmod
from .. import db
from . import dumpsys
from .sync import _store, record_installs

_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
_UNCONVERTIBLE = (ValueError, OverflowError, OSError)


class IngestError(Exception):
    """The upload is malformed. Nothing from it was written to the database."""


@dataclass
class IngestResult:
    new: int                       # sessions inserted
    updated: int                   # sessions extended
    events: int                    # events parsed, carried ones included
    carry: str                     # event lines to pass to the next ingest; "" if nothing is open
    last_event_ms: int | None
    keep_from_ms: int              # a phone that re-sends instead of carrying may delete what is older


def trailing_open(events: list[dumpsys.Event]) -> float | None:
    """Start time of a foreground session still open after the last event, if any."""
    cur: dumpsys.Event | None = None
    for e in events:
        if e.type in dumpsys.FOREGROUND:
            if not cur or (cur.package, cur.cls) != (e.package, e.cls):
                cur = e
        elif e.type in dumpsys.BACKGROUND:
            if cur and cur.package == e.package and cur.cls == e.cls:
                cur = None
        elif e.type in dumpsys.SCREEN_OFF or e.type == "DEVICE_STARTUP":
            cur = None
    return cur.ts if cur else None


def format_events(events: list[dumpsys.Event]) -> str:
    """Event lines that `dumpsys.parse_events` reads back as the same events."""
    lines = []
    for e in events:
        pairs = [("type", e.type), ("package", e.package)]
        pairs += [(k, v) for k, v in (("class", e.cls), ("instanceId", e.instance)) if v]
        fields = [f"time={round(e.ts * 1000)}"]
        fields += [f'{k}="{v}"' if not v or any(c.isspace() for c in v) else f"{k}={v}" for k, v in pairs]
        lines.append(" ".join(fields) + "\n")
    return "".join(lines)


def local_time(ms: int) -> str:
    """Epoch milliseconds as the local time string `record_installs` takes.

    Raises ValueError, OverflowError or OSError if the timestamp cannot make that round trip.
    """
    text = datetime.fromtimestamp(ms / 1000).strftime(_TIME_FORMAT)
    datetime.strptime(text, _TIME_FORMAT)
    return text


def _parse_header(line: str) -> tuple[float | None, dict[str, str | None]]:
    """(now in seconds or None if unknown, installed state) from a header line."""
    try:
        header = json.loads(line)
        if not isinstance(header, dict):
            raise IngestError("upload header is not a JSON object")
        if type(header.get("v")) is not int or header["v"] != 1:
            raise IngestError("unsupported upload version")
        now_ms = header.get("now_ms")
        if type(now_ms) is not int:
            raise IngestError("upload header needs an integer now_ms")
        installed = header.get("installed", {})
        if not isinstance(installed, dict) or not all(ms is None or type(ms) is int for ms in installed.values()):
            raise IngestError("installed must map package names to milliseconds or null")
        for package in installed:
            package.encode()                       # a lone surrogate cannot be stored
        local_time(now_ms)
        state = {p: local_time(ms) if ms else None for p, ms in installed.items()}
    except (*_UNCONVERTIBLE, RecursionError) as e:
        raise IngestError(f"bad upload header: {e}") from e
    return now_ms / 1000 or None, state


def _parse_events(text: str) -> list[dumpsys.Event]:
    try:
        events = dumpsys.parse_events(text)
        for e in events[:1] + events[-1:]:         # sorted, so the ends bound the rest
            datetime.fromtimestamp(e.ts)
    except _UNCONVERTIBLE as e:
        raise IngestError(f"bad event time: {e}") from e
    return events


def ingest_text(conn: sqlite3.Connection, text: str, *, carry: str = "", cfg: dict | None = None,
                source: str = "phone-app", installs: bool = True) -> IngestResult:
    """Store one upload (header line + event lines), continuing from the previous `carry`.

    `installs=False` skips the installed-apps snapshot: an old upload ingested late would
    otherwise record apps installed since then as uninstalled.
    """
    cfg = cfg or cfgmod.config()
    header, _, body = text.partition("\n")
    now, installed = _parse_header(header)
    events = _parse_events(f"{carry}\n{body}")

    ignore = cfg.get("phone", {}).get("ignore", [])
    sessions = dumpsys.build_sessions(events, now=now, ignore=ignore, source=source)
    res = _store(conn, sessions, dumpsys.phone_events(events, source=source), cfg)
    if now:
        if installs and installed:
            record_installs(conn, installed, now)
        last = db.get_meta(conn, "phone_last_sync")
        if last is None or now > float(last):      # re-ingesting an old upload must not move it back
            db.set_meta(conn, "phone_last_sync", str(now))

    open_since = trailing_open(events)
    keep_from = open_since if open_since is not None else (events[-1].ts if events else now or 0)
    return IngestResult(
        new=res.new, updated=res.updated, events=len(events),
        carry="" if open_since is None else format_events([e for e in events if e.ts >= open_since]),
        last_event_ms=round(events[-1].ts * 1000) if events else None,
        keep_from_ms=int(keep_from * 1000))
