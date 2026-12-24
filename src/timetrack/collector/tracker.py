"""Session state machine. Pure: all times are passed in, all writes go to a Sink.

At any moment the desired session is derived from (suspended, locked, idle,
focus) in that priority order. Whenever it changes, the open session is closed
and a new one opened at the transition time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..db import Session
from .niri import Focus

LOCKSCREEN = "lockscreen"


class Sink(Protocol):
    def insert(self, s: Session) -> int: ...
    def update_end(self, row_id: int, end_ts: float, open_: bool) -> None: ...


@dataclass(frozen=True)
class Key:
    app_id: str
    title: str
    afk: bool
    reason: str | None = None


@dataclass
class _Open:
    start: float
    key: Key
    row_id: int | None = None


class Tracker:
    def __init__(self, sink: Sink, *, device: str = "laptop", source: str = "niri",
                 min_session: float = 1.0, flush_interval: float = 30.0):
        self.sink = sink
        self.device = device
        self.source = source
        self.min_session = min_session
        self.flush_interval = flush_interval
        self.focus: Focus | None = None
        self.idle = False
        self.locked = False
        self.suspended = False
        self.last_wake: float = 0.0
        self.cur: _Open | None = None
        self._last_flush = 0.0

    # ---- inputs -------------------------------------------------------
    def set_focus(self, t: float, focus: Focus | None) -> None:
        self.focus = focus
        self._sync(t)

    def set_idle(self, t: float, idle: bool) -> None:
        """`t` is when the user actually went idle (callers backdate by the timeout)."""
        if idle == self.idle:
            return
        self.idle = idle
        if idle and self.cur:
            t = max(t, self.cur.start)
        self._sync(t)

    def set_locked(self, t: float, locked: bool) -> None:
        if locked == self.locked:
            return
        self.locked = locked
        if not locked:
            self.idle = False       # unlocking needs input
        self._sync(t)

    def suspend(self, t: float) -> None:
        if self.suspended:
            return
        if self.cur:
            t = max(t, self.cur.start)
        self.suspended = True
        self._sync(t)

    def wake(self, t: float) -> None:
        if not self.suspended:
            return
        self.suspended = False
        self.idle = False
        self.last_wake = t
        self._sync(t)

    def tick(self, t: float) -> bool:
        """Periodic call; flushes the open session every flush_interval. Returns True if flushed."""
        if t - self._last_flush >= self.flush_interval:
            self.flush(t)
            return True
        return False

    def flush(self, t: float) -> None:
        self._last_flush = t
        if not self.cur or t <= self.cur.start:
            return
        if self.cur.row_id is None:
            self.cur.row_id = self.sink.insert(self._session(self.cur, t, open_=True))
        else:
            self.sink.update_end(self.cur.row_id, t, True)

    def close(self, t: float) -> None:
        if self.cur:
            self._close(self.cur, t)
            self.cur = None

    # ---- internals ----------------------------------------------------
    def desired(self) -> Key | None:
        if self.suspended:
            return None
        if self.locked:
            return Key(LOCKSCREEN, "", True, "locked")
        if self.focus is None:
            return None
        if self.idle:
            return Key(self.focus.app_id, self.focus.title, True, "idle")
        return Key(self.focus.app_id, self.focus.title, False)

    def _sync(self, t: float) -> None:
        want = self.desired()
        cur = self.cur
        if cur and cur.key == want:
            return
        start = t
        if cur:
            tiny = (t - cur.start) < self.min_session and not cur.key.afk and cur.row_id is None
            if tiny:
                # Title flicker / alt-tab pass-through: give the time to the next session.
                if want and not want.afk:
                    start = cur.start
            else:
                self._close(cur, t)
        self.cur = _Open(start, want) if want else None

    def _close(self, o: _Open, t: float) -> None:
        if t <= o.start:
            return
        if o.row_id is None:
            self.sink.insert(self._session(o, t, open_=False))
        else:
            self.sink.update_end(o.row_id, t, False)

    def _session(self, o: _Open, end: float, open_: bool) -> Session:
        return Session(start_ts=o.start, end_ts=end, device=self.device, app_id=o.key.app_id,
                       title=o.key.title, afk=o.key.afk, detail=o.key.reason,
                       source=self.source, open=open_)
