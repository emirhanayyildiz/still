"""Laptop Do Not Disturb during focus sessions (noctalia shell).

When a session starts, the current DND state is saved in meta (`focus_dnd_prior`) and DND is
turned on; when no session is running any more, the saved state is put back and forgotten. The
saved state lives in the DB, so a collector restart mid-session neither forgets to restore it
nor mistakes its own "on" for the user's. Timetrack's own focus alerts are sent as critical so
they can still show (see nudges.py).
"""

from __future__ import annotations

import logging
import sqlite3
import subprocess
from collections.abc import Callable

from .. import db

log = logging.getLogger(__name__)

STATUS = ["noctalia", "msg", "notification-dnd-status"]
PRIOR_KEY = "focus_dnd_prior"
RETRY_S = 60.0

Runner = Callable[[list[str]], tuple[bool, str]]


def set_argv(state: str) -> list[str]:
    return ["noctalia", "msg", "notification-dnd-set", state]


def default_runner(argv: list[str]) -> tuple[bool, str]:
    try:
        r = subprocess.run(argv, text=True, capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("%s failed: %s", argv[0], type(e).__name__)
        return False, ""
    return r.returncode == 0, r.stdout


class FocusDnd:
    def __init__(self, conn: sqlite3.Connection, run: Runner | None = None, enabled: bool = True):
        self.conn, self.run, self.enabled = conn, run or default_runner, enabled
        self._retry_at = 0.0
        # we switched DND on for the current/last session (a restart mid-session still knows)
        self.held = db.get_meta(conn, PRIOR_KEY) == "off"

    def sync(self, t: float, active: bool) -> None:
        """Call every tick: `active` = a focus session is running now."""
        prior = db.get_meta(self.conn, PRIOR_KEY) or ""
        if active and not prior and self.enabled and t >= self._retry_at:
            ok, out = self.run(STATUS)
            state = out.strip().lower()
            if not ok or state not in ("on", "off"):
                log.warning("could not read Do Not Disturb state; not touching it (retry in %.0fs)", RETRY_S)
                self._retry_at = t + RETRY_S
                return
            db.set_meta(self.conn, PRIOR_KEY, state)        # saved before changing anything
            self.held = False
            if state == "off":
                ok, _ = self.run(set_argv("on"))
                self.held = ok
                log.info("focus session: Do Not Disturb on")
        elif not active and prior and t >= self._retry_at:
            ok = True
            if prior == "off":
                # only undo what we did: if it no longer reads "on" the user changed it meanwhile
                read, out = self.run(STATUS)
                state = out.strip().lower()
                if not read or state not in ("on", "off"):
                    self._retry_at = t + RETRY_S
                    return
                if state == "on":
                    ok, _ = self.run(set_argv("off"))
                else:
                    self.held = False
            if ok:
                db.set_meta(self.conn, PRIOR_KEY, "")
                log.info("focus session over: Do Not Disturb back to %s", prior)
            else:
                self._retry_at = t + RETRY_S
