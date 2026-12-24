"""Parse `adb shell dumpsys usagestats` output into sessions and phone events.

Format (from AOSP UserUsageStatsService.printEvent): one event per line as
space-separated key=value pairs, e.g.

    time=1730361000123 type=ACTIVITY_RESUMED package=com.instagram.android
        class=com.instagram.mainactivity.InstagramMainActivity instanceId=58312
        taskRootPackage=com.instagram.android taskRootClass=... flags=0x0

`-c` and `file daily` print raw epoch milliseconds; the default human mode
prints time="2026-10-31 15:00:00" in the phone's local time (also accepted).
Unknown keys and non-event lines are ignored, so new Android versions that add
fields keep parsing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable
from zoneinfo import ZoneInfo

from ..db import Session

_PAIR = re.compile(r'(\w+)=("[^"]*"|\S+)')

FOREGROUND = {"ACTIVITY_RESUMED", "MOVE_TO_FOREGROUND"}
BACKGROUND = {"ACTIVITY_PAUSED", "MOVE_TO_BACKGROUND", "ACTIVITY_STOPPED"}
SCREEN_OFF = {"SCREEN_NON_INTERACTIVE", "KEYGUARD_SHOWN", "DEVICE_SHUTDOWN"}
# Numeric fallbacks (UsageEvents.Event constants) in case a build prints numbers.
_NUMERIC = {"1": "ACTIVITY_RESUMED", "2": "ACTIVITY_PAUSED", "23": "ACTIVITY_STOPPED",
            "12": "NOTIFICATION_INTERRUPTION", "15": "SCREEN_INTERACTIVE",
            "16": "SCREEN_NON_INTERACTIVE", "17": "KEYGUARD_SHOWN", "18": "KEYGUARD_HIDDEN",
            "26": "DEVICE_SHUTDOWN", "27": "DEVICE_STARTUP"}


@dataclass(frozen=True)
class Event:
    ts: float                 # epoch seconds
    type: str
    package: str
    cls: str = ""
    instance: str = ""


def _parse_time(raw: str, tz: ZoneInfo | None) -> float | None:
    raw = raw.strip('"')
    if raw.isdigit():
        return int(raw) / 1000.0
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return dt.replace(tzinfo=tz).timestamp() if tz else dt.timestamp()


def parse_events(text: str, tz: ZoneInfo | None = None) -> list[Event]:
    """All event lines in the dump, de-duplicated and sorted by time (ties keep line order)."""
    seen: dict[Event, None] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("time="):
            continue
        kv = {k: v.strip('"') for k, v in _PAIR.findall(line)}
        if "type" not in kv or "package" not in kv:
            continue
        ts = _parse_time(kv["time"], tz)
        if ts is None:
            continue
        etype = _NUMERIC.get(kv["type"], kv["type"])
        seen[Event(ts, etype, kv["package"], kv.get("class", ""), kv.get("instanceId", ""))] = None
    return sorted(seen, key=lambda e: (e.ts, e.type not in BACKGROUND))


def build_sessions(events: Iterable[Event], *, now: float | None = None, ignore: Iterable[str] = (),
                   min_seconds: float = 1.0, source: str = "dumpsys") -> list[Session]:
    """Foreground sessions from resume/pause pairs.

    One app is in the foreground at a time: a resume of another activity ends
    the current one even if its pause is missing. A different activity of the
    same app starts a new session, so `detail` records which screen it was
    (e.g. a reels viewer vs the feed). Screen off / keyguard / shutdown end the
    session; anything still open at DEVICE_STARTUP is dropped (end unknown).
    """
    ignore = set(ignore)
    out: list[Session] = []
    cur: Event | None = None

    def close(t: float) -> None:
        nonlocal cur
        if cur and cur.package not in ignore and t - cur.ts >= min_seconds:
            out.append(Session(start_ts=cur.ts, end_ts=t, device="phone", app_id=cur.package,
                               detail=cur.cls.rsplit(".", 1)[-1] or None, source=source,
                               dedupe_key=f"phone:{cur.package}:{int(cur.ts * 1000)}"))
        cur = None

    for e in events:
        if e.type in FOREGROUND:
            if cur and (cur.package, cur.cls) == (e.package, e.cls):
                continue
            close(e.ts)
            cur = e
        elif e.type in BACKGROUND:
            if cur and cur.package == e.package and (
                    cur.cls == e.cls and (not cur.instance or not e.instance or cur.instance == e.instance)):
                close(e.ts)
        elif e.type in SCREEN_OFF:
            close(e.ts)
        elif e.type == "DEVICE_STARTUP":
            cur = None
    if cur and now is not None:
        close(now)
    return out


def phone_events(events: Iterable[Event], source: str = "dumpsys") -> list[tuple[float, str, str, str]]:
    """Unlocks, screen on/off and notifications as (ts, kind, package, source)."""
    kinds = {"KEYGUARD_HIDDEN": "unlock", "SCREEN_INTERACTIVE": "screen_on",
             "SCREEN_NON_INTERACTIVE": "screen_off", "NOTIFICATION_INTERRUPTION": "notification"}
    return [(e.ts, kinds[e.type], e.package if e.type == "NOTIFICATION_INTERRUPTION" else "", source)
            for e in events if e.type in kinds]
