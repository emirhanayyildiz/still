"""Import ActivityWatch-for-Android JSON exports.

Export shape (ActivityWatch data model): {"buckets": {<id>: {"id", "type",
"client", "hostname", "events": [{"timestamp": ISO-8601 UTC, "duration": s,
"data": {...}}]}}}. aw-android writes a "currentwindow" bucket whose events
carry data.app (friendly name), data.package and data.classname, and an
"os.lockscreen.unlocks" bucket of zero-length unlock events. A single-bucket
export (the bucket object itself) is accepted too.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..db import Session


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def _buckets(doc: dict) -> list[dict]:
    if "buckets" in doc:
        b = doc["buckets"]
        return list(b.values()) if isinstance(b, dict) else list(b)
    if "events" in doc:
        return [doc]
    raise ValueError("not an ActivityWatch export (no 'buckets' or 'events' key)")


def _is_android(bucket: dict) -> bool:
    text = " ".join(str(bucket.get(k, "")) for k in ("id", "client", "hostname")).lower()
    return "android" in text


def load(path: Path | str, min_seconds: float = 1.0) -> tuple[list[Session], list[tuple], dict[str, str]]:
    """Returns (sessions, phone_events, package->friendly name seen in the export)."""
    doc = json.loads(Path(path).read_text())
    sessions: list[Session] = []
    events: list[tuple] = []
    names: dict[str, str] = {}
    for bucket in _buckets(doc):
        btype = bucket.get("type", "")
        bid = bucket.get("id", "aw")
        for ev in bucket.get("events", []):
            start = _ts(ev["timestamp"])
            data = ev.get("data", {})
            if btype == "os.lockscreen.unlocks" or "unlock" in bid:
                events.append((start, "unlock", "", "aw-android"))
                continue
            if btype != "currentwindow" or not _is_android(bucket):
                continue
            dur = float(ev.get("duration", 0))
            pkg = data.get("package") or data.get("app")
            if not pkg or dur < min_seconds:
                continue
            if data.get("app") and data.get("package"):
                names[pkg] = data["app"]
            cls = (data.get("classname") or "").rsplit(".", 1)[-1] or None
            sessions.append(Session(start_ts=start, end_ts=start + dur, device="phone", app_id=pkg,
                                    detail=cls, source="aw-android",
                                    dedupe_key=f"phone:{pkg}:{int(start * 1000)}"))
    return sessions, events, names
