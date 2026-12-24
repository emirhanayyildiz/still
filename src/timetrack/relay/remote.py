"""Remote control: commands the phone sends up the relay (`/cmd/`), and the laptop status it sees.

Every command maps to a fixed argv from an allowlist, or (focus and "later" commands) to DB writes
only; nothing from the phone reaches a shell, and only plain http(s) links are opened. A command runs once (its seq must beat the last one run) and
only while fresh, so a "lock" or "sleep" sent while the laptop slept doesn't fire when it wakes.
Protocol: protocol/README.md.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from .. import db
from . import pairing
from .crypto import CryptoError, aad, open_gz

log = logging.getLogger(__name__)

MAX_AGE_MS = 120_000
CLIP_KEEP_MS = 120_000
TEXT_MAX = 10_000
POWER_DIR = Path("/sys/class/power_supply")
SINK = "@DEFAULT_AUDIO_SINK@"
_LINK = re.compile(r"https?://[^\s]+", re.IGNORECASE)

# (ok, stdout)
Runner = Callable[..., tuple[bool, str]]

FIXED: dict[str, list[str]] = {
    "screen_off": ["niri", "msg", "action", "power-off-monitors"],
    "screen_on": ["niri", "msg", "action", "power-on-monitors"],
    "lock": ["noctalia", "msg", "session", "lock"],
    "sleep": ["systemctl", "suspend"],
}
MEDIA = {"play_pause": "play-pause", "next": "next", "previous": "previous"}
VOLUME = {"up": ["wpctl", "set-volume", SINK, "5%+"], "down": ["wpctl", "set-volume", SINK, "5%-"],
          "mute": ["wpctl", "set-mute", SINK, "toggle"]}


def default_runner(argv: list[str], stdin: str | None = None) -> tuple[bool, str]:
    try:
        r = subprocess.run(argv, input=stdin, text=True, capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("%s failed: %s", argv[0], type(e).__name__)
        return False, ""
    return r.returncode == 0, r.stdout


def _steps(c: dict) -> list[tuple[list[str], str | None]]:
    """The argv (and stdin) a command runs; ValueError for anything not on the list."""
    name, args = c.get("cmd"), c.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("args must be an object")  # noqa: TRY004 (one error type for every bad command)
    if name in FIXED:
        return [(FIXED[name], None)]
    if name == "media" and args.get("action") in MEDIA:
        return [(["playerctl", MEDIA[args["action"]]], None)]
    if name == "volume" and args.get("action") in VOLUME:
        return [(VOLUME[args["action"]], None)]
    if name == "clip_get":
        return [(["wl-paste", "--no-newline"], None)]
    if name == "send":
        text = args.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX:
            raise ValueError("send needs text of 1-10000 chars")
        preview = text.strip()[:120]
        steps = [(["wl-copy"], text), (["notify-send", "-a", "timetrack", "From phone (copied)", preview], None)]
        link = text.strip()
        if _LINK.fullmatch(link):
            steps.append((["xdg-open", link], None))
        return steps
    raise ValueError(f"unknown command {name!r}")


FOCUS_MIN, FOCUS_MAX = 5, 180
DB_CMDS = ("focus_start", "focus_stop", "chill_start", "chill_stop", "later_add", "later_done")
CHILL_MIN, CHILL_MAX = 5, 240


def _int(v: object) -> bool:
    return type(v) is int          # bool is an int subclass, and true is not a length


def _check_db_cmd(name: str, args: dict) -> None:
    """ValueError unless the args of a DB-only command are exactly right."""
    if name == "focus_start":
        m = args.get("minutes")
        if not _int(m) or not FOCUS_MIN <= m <= FOCUS_MAX:
            raise ValueError("focus_start needs minutes 5-180")
    elif name == "chill_start":
        m = args.get("minutes")
        if not _int(m) or not CHILL_MIN <= m <= CHILL_MAX:
            raise ValueError("chill_start needs minutes 5-240")
    elif name == "later_add":
        text = args.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX:
            raise ValueError("later_add needs text of 1-10000 chars")
    elif name == "later_done":
        if not _int(args.get("id")):
            raise ValueError("later_done needs an int id")


def start_focus(conn: sqlite3.Connection, now: float, minutes: int, source: str) -> float:
    """Start (or restart) a focus session; the collector picks it up. Returns its end (epoch s)."""
    until = now + minutes * 60
    db.set_meta(conn, "focus_started", str(now))
    db.set_meta(conn, "focus_until", str(until))
    db.set_meta(conn, "focus_source", source)
    db.set_meta(conn, "focus_stopped_at", "")
    db.set_meta(conn, "chill_until", "")        # focusing ends a chill
    return until


def stop_focus(conn: sqlite3.Connection, now: float) -> bool:
    """End the running session early; True if one was running. The stop time is kept for the snapshot."""
    until = db.get_meta(conn, "focus_until")
    if not until:
        return False
    try:
        running = float(until) > now
    except ValueError:
        db.set_meta(conn, "focus_until", "")
        return False
    if running:     # a session that already ended keeps its end time, so the snapshot still shows it
        db.set_meta(conn, "focus_until", "")
        db.set_meta(conn, "focus_stopped_at", str(now))
    return running


def _notify(title: str, body: str) -> list[str]:
    return ["notify-send", "-a", "timetrack", title, body]


def _run_db_cmd(conn: sqlite3.Connection, name: str, args: dict, now_ms: int, run: Runner) -> bool:
    now = now_ms / 1000
    if name == "focus_start":
        start_focus(conn, now, args["minutes"], "phone")
        run(_notify("Focus session", f"Focus: {args['minutes']} min, started from your phone"), None)
        return True
    if name == "focus_stop":
        stop_focus(conn, now)
        return True
    if name == "chill_start":
        stop_focus(conn, now)                  # chilling ends a laptop session; no summary, no notification
        db.set_meta(conn, "chill_until", str(now + args["minutes"] * 60))
        return True
    if name == "chill_stop":
        db.set_meta(conn, "chill_until", "")
        return True
    if name == "later_add":
        db.add_later(conn, args["text"], now)
        preview = args["text"].strip()[:120]
        run(_notify("Saved for later", preview), None)
        return True
    return db.later_done(conn, args["id"], now)


def _set(conn: sqlite3.Connection, key: str, value: object) -> None:
    db.set_meta(conn, key, json.dumps(value))


def _get(conn: sqlite3.Connection, key: str):
    raw = db.get_meta(conn, key)
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def handle(conn: sqlite3.Connection, seq: int, c: dict, now_ms: int, run: Runner | None = None) -> bool:
    """Run one decrypted command if it is new and fresh; True if it ran."""
    run = run or default_runner
    if seq <= int(db.get_meta(conn, "remote_last_seq") or 0):
        return False
    # recorded before running, so a crash part-way never runs it twice
    db.set_meta(conn, "remote_last_seq", str(seq))
    sent = c.get("sent_ms") if isinstance(c, dict) else None
    if type(sent) is not int or now_ms - sent > MAX_AGE_MS:
        log.info("command %d dropped: too old or undated", seq)
        return False
    name = c.get("cmd")
    try:
        if name in DB_CMDS:
            args = c.get("args") or {}
            if not isinstance(args, dict):
                raise ValueError("args must be an object")
            _check_db_cmd(name, args)
        else:
            steps = _steps(c)
    except ValueError as e:
        log.warning("command %d refused: %s", seq, e)
        return False
    if name in DB_CMDS:
        ok = _run_db_cmd(conn, name, args, now_ms, run)
        _set(conn, "remote_last_cmd", {"cmd": name, "ok": ok, "at": now_ms})
        log.info("ran %s from the phone (%s)", name, "ok" if ok else "failed")
        return True
    # the first step is the command itself; a notification or opening a link after it is extra
    ok, out = run(*steps[0])
    for argv, stdin in steps[1:]:
        run(argv, stdin)
    if ok and name in ("screen_off", "screen_on"):
        _set(conn, "remote_screen", "off" if name == "screen_off" else "on")
    if ok and name == "lock":
        _set(conn, "remote_locked_at", now_ms)
    if name == "clip_get":
        _set(conn, "remote_clip", {"text": out[:TEXT_MAX], "at": now_ms} if ok else None)
    _set(conn, "remote_last_cmd", {"cmd": name, "ok": ok, "at": now_ms})
    log.info("ran %s from the phone (%s)", name, "ok" if ok else "failed")
    return True


def process_commands(conn: sqlite3.Connection, client, rc: pairing.RelayConfig,
                     run: Runner | None = None, now_ms: int | None = None) -> int:
    """Read, run and delete every waiting command; returns how many ran."""
    ran = 0
    for seq, blob in client.list_cmd(0):
        try:
            c = json.loads(open_gz(rc.key, aad(rc.mailbox_id, "cmd", seq), blob))
            if not isinstance(c, dict):
                raise ValueError  # noqa: TRY004
        except (CryptoError, ValueError, UnicodeDecodeError):
            log.warning("command %d could not be read; dropped", seq)
        else:
            if handle(conn, seq, c, now_ms if now_ms is not None else int(time.time() * 1000), run):
                ran += 1
        client.delete_cmd(seq)
    return ran


def _battery(power_dir: Path | None) -> tuple[int | None, bool | None]:
    if power_dir is None:
        return None, None
    for bat in sorted(power_dir.glob("BAT*")):
        try:
            level = int((bat / "capacity").read_text().strip())
            state = (bat / "status").read_text().strip()
        except (OSError, ValueError):
            continue
        return level, state in ("Charging", "Full")
    return None, None


def _media(run: Runner) -> dict | None:
    ok, out = run(["playerctl", "metadata", "--format", "{{status}}\t{{artist}}\t{{title}}"], None)
    parts = out.rstrip("\n").split("\t")
    if not ok or len(parts) != 3:
        return None
    status, artist, title = parts
    return {"title": title, "artist": artist, "playing": status == "Playing"}


def status(conn: sqlite3.Connection, now_ms: int, run: Runner | None = None,
           power_dir: Path | None = POWER_DIR, awake_since_ms: int | None = None) -> dict:
    """The snapshot's `laptop` object."""
    run = run or default_runner
    level, charging = _battery(power_dir)
    clip = _get(conn, "remote_clip")
    if not isinstance(clip, dict) or now_ms - int(clip.get("at") or 0) > CLIP_KEEP_MS:
        clip = None
    return {
        "battery": level,
        "charging": charging,
        "awake_since": awake_since_ms,
        "screen": _get(conn, "remote_screen"),
        "locked_at": _get(conn, "remote_locked_at"),
        "media": _media(run),
        "clipboard": clip,
        "last_cmd": _get(conn, "remote_last_cmd"),
    }
