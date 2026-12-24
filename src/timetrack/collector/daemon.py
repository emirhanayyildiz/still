"""The laptop collector daemon (asyncio, event driven).

Inputs:
  * niri IPC event stream (focused window app_id + title), auto-reconnecting
  * swayidle (ext-idle-notify): idle/resume, plus logind lock/unlock and sleep/wake
  * optional lock poll command (DMS: `dms ipc call lock isLocked`)
  * playerctl, consulted only when idle fires, so a playing video in the
    focused app counts as active
  * a 5 s tick that flushes the open session and detects suspend by comparing
    wall-clock time with CLOCK_MONOTONIC (which stops during suspend)
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import signal
import time

from .. import config as cfgmod
from .. import db
from ..categories import Categorizer
from ..sites import extract_site, is_short_form, label_for, should_redact
from .dnd import FocusDnd
from .niri import Focus, NiriState, socket_path
from .nudges import Current, Nudger
from .tracker import Tracker

log = logging.getLogger("timetrack.collector")

TICK = 5.0
SUSPEND_GAP = 30.0
MEDIA_POLL = 15.0
LIMIT_CHECK = 300.0


class DbSink:
    """Fills in site/category/score, then writes to SQLite."""

    def __init__(self, conn, categorizer: Categorizer, cfg: dict):
        self.conn, self.categorizer, self.cfg = conn, categorizer, cfg

    def insert(self, s: db.Session) -> int:
        if not s.afk:
            s.site = extract_site(s.app_id, s.title, self.cfg)
            s.category, s.score = self.categorizer.classify(s.device, s.app_id, s.title, s.site, self.cfg)
        log.debug("session %s %.0fs %s | %s", "afk" if s.afk else "", s.duration, s.app_id, s.title)
        return db.insert_session(self.conn, s)

    def update_end(self, row_id: int, end_ts: float, open_: bool) -> None:
        db.update_session_end(self.conn, row_id, end_ts, open_)


def player_matches(player: str, app_id: str) -> bool:
    """playerctl names look like 'firefox.instance_1_74', 'spotify', 'mpv'."""
    p = player.split(".")[0].lower()
    a = app_id.lower()
    return bool(p) and (p in a or a.rsplit(".", 1)[-1] in p)


def _meta_float(conn, key: str) -> float | None:
    try:
        return float(db.get_meta(conn, key) or "")
    except ValueError:
        return None


async def _run(*cmd: str, timeout: float = 5.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        return ""
    return out.decode(errors="replace")


class Collector:
    def __init__(self, conn, cfg: dict | None = None):
        self.cfg = cfg or cfgmod.config()
        c = self.cfg["collector"]
        self.afk_timeout = float(c["afk_timeout"])
        self.media_active = bool(c.get("media_counts_as_active", True))
        self.lock_cmd = c.get("lock_poll_command") or ""
        self.lock_interval = float(c.get("lock_poll_interval", 10))
        self.conn = conn
        self.state = NiriState()
        self.tracker = Tracker(DbSink(conn, Categorizer(), self.cfg),
                               min_session=float(c["min_session_seconds"]),
                               flush_interval=float(c["flush_interval"]))
        self._watching: asyncio.Task | None = None
        self._stop = asyncio.Event()
        n = self.cfg.get("nudges", {})
        dt = n.get("downtime", [23, 6])
        self.nudger = Nudger(self._notify, short_form_minutes=float(n.get("short_form_minutes", 5)),
                             break_after_minutes=float(n.get("break_after_minutes", 90)),
                             downtime=tuple(dt) if dt else None)
        self.recap_hour = n.get("recap_hour", 22)
        self.nudges_on = bool(n.get("enabled", True)) and bool(shutil.which("notify-send"))
        focus_cfg = self.cfg.get("focus") or {}
        self.dnd = FocusDnd(conn, enabled=bool(focus_cfg.get("laptop_dnd", True)) and bool(shutil.which("noctalia")))
        self.nudger.dnd_held = lambda: self.dnd.held
        self._classified: dict = {}
        self._last_limit_check = 0.0

    # ---- nudges -----------------------------------------------------------
    def _notify(self, title: str, body: str, urgent: bool = False) -> None:
        log.info("nudge: %s — %s", title, body)
        argv = ["notify-send", "-a", "timetrack", *(["-u", "critical"] if urgent else []), title, body]
        asyncio.get_running_loop().create_task(_run(*argv))

    def _current(self) -> Current | None:
        cur = self.tracker.cur
        if cur is None:
            return None
        k = cur.key
        if k not in self._classified:
            site = extract_site(k.app_id, k.title, self.cfg)
            _, score = self.tracker.sink.categorizer.classify("laptop", k.app_id, k.title, site, self.cfg)
            self._classified = {k: Current(label_for("laptop", k.app_id, k.title, site, self.cfg), score,
                                           k.afk, is_short_form(site, k.title))}
        return self._classified[k]

    def _nudge_tick(self, now: float) -> None:
        if not self.nudges_on:
            return
        self.nudger.set_chill(now, _meta_float(self.conn, "chill_until") or 0.0)
        hour = time.localtime(now).tm_hour
        if not self.nudger.chilling:
            self.nudger.set_focus(now, _meta_float(self.conn, "focus_until"), _meta_float(self.conn, "focus_started"))
            self.nudger.tick(now, self._current(), hour)
            self._maybe_recap(now, hour)
        if now - self._last_limit_check >= LIMIT_CHECK:
            self._last_limit_check = now
            from ..insights import data
            from ..insights.engine import limit_usage
            day = data.today(self.cfg)
            df = data.load(self.conn, *data.day_bounds(day, self.cfg), cfg=self.cfg)
            self.nudger.check_limits(day, limit_usage(df, self.cfg))

    # ---- niri -----------------------------------------------------------
    def _focus(self) -> Focus | None:
        f = self.state.focus
        if f and should_redact(f.app_id, f.title, self.cfg):
            return Focus(f.app_id, "[redacted]")
        return f

    async def niri_loop(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            path = socket_path()
            try:
                if not path:
                    raise ConnectionError("no niri socket found")
                reader, writer = await asyncio.open_unix_connection(path, limit=16 * 2**20)
                writer.write(b'"EventStream"\n')
                await writer.drain()
                reply = json.loads(await reader.readline())
                if "Ok" not in reply:
                    raise ConnectionError(f"niri refused event stream: {reply}")
                log.info("connected to niri at %s", path)
                backoff = 1.0
                while line := await reader.readline():
                    self.state.apply(json.loads(line))
                    self.tracker.set_focus(time.time(), self._focus())
                raise ConnectionError("niri closed the event stream")
            except (OSError, ConnectionError, ValueError) as e:
                log.warning("niri: %s; reconnecting in %.0fs", e, backoff)
                self.state = NiriState()
                self.tracker.set_focus(time.time(), None)
                try:
                    await asyncio.wait_for(self._stop.wait(), backoff)
                except TimeoutError:
                    pass
                backoff = min(backoff * 2, 30.0)

    def _maybe_recap(self, now: float, hour: int) -> None:
        """Once a day at recap_hour: score, top distraction and short-form so far."""
        if self.recap_hour is None or hour != int(self.recap_hour):
            return
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        if db.get_meta(self.conn, "recap_sent") == today:
            return
        db.set_meta(self.conn, "recap_sent", today)
        from ..insights import data, metrics
        from ..insights.engine import short_form
        from ..insights.metrics import fmt_dur
        df = data.load(self.conn, *data.day_bounds(data.today(self.cfg), self.cfg), cfg=self.cfg)
        if df.empty:
            return
        t = metrics.totals(df)
        dis = metrics.top(df[df["score"] < 0], "label", n=1)
        worst = f" Top distraction: {dis.iloc[0]['label']} {fmt_dur(dis.iloc[0]['dur'])}." if not dis.empty else ""
        sf = short_form(df)["dur"].sum()
        self._notify("Today so far", f"Score {t['score']:.0f}/100 · productive {fmt_dur(t['productive'])} · "
                     f"distracting {fmt_dur(t['distracting'])}.{worst} Shorts/Reels: {fmt_dur(sf)}.")

    # ---- idle / lock / sleep -------------------------------------------
    async def _media_playing(self) -> bool:
        if not self.media_active or not shutil.which("playerctl") or not self.tracker.focus:
            return False
        out = await _run("playerctl", "-a", "metadata", "--format", "{{playerName}}\t{{status}}")
        app = self.tracker.focus.app_id
        return any(status == "Playing" and player_matches(player, app)
                   for player, _, status in (ln.partition("\t") for ln in out.splitlines()))

    async def _watch_media(self) -> None:
        """Idle fired while media plays: stay active until playback stops."""
        while await self._media_playing():
            await asyncio.sleep(MEDIA_POLL)
        log.info("media stopped while idle -> afk")
        self.tracker.set_idle(time.time(), True)

    def _cancel_watch(self) -> None:
        if self._watching:
            self._watching.cancel()
            self._watching = None

    async def on_swayidle(self, word: str) -> None:
        now = time.time()
        if word == "idle":
            if await self._media_playing():
                log.info("idle, but focused app is playing media -> still active")
                self._cancel_watch()
                self._watching = asyncio.create_task(self._watch_media())
            else:
                self.tracker.set_idle(now - self.afk_timeout, True)
        elif word == "resume":
            self._cancel_watch()
            self.tracker.set_idle(now, False)
        elif word == "lock":
            self.tracker.set_locked(now, True)
        elif word == "unlock":
            self.tracker.set_locked(now, False)
        elif word == "sleep":
            self._cancel_watch()
            self.tracker.suspend(now)
            self.tracker.flush(now)
        elif word == "wake":
            self.tracker.wake(now)
        log.info("swayidle: %s", word)

    async def swayidle_loop(self) -> None:
        if not shutil.which("swayidle"):
            log.error("swayidle not installed: AFK detection disabled (sudo apt install swayidle)")
            return
        t = int(self.afk_timeout)
        cmd = ["swayidle", "-w", "timeout", str(t), "echo idle", "resume", "echo resume",
               "before-sleep", "echo sleep", "after-resume", "echo wake",
               "lock", "echo lock", "unlock", "echo unlock"]
        while not self._stop.is_set():
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            try:
                while line := await proc.stdout.readline():
                    await self.on_swayidle(line.decode().strip())
            finally:
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
            log.warning("swayidle exited (%s); restarting in 5s", proc.returncode)
            await asyncio.sleep(5)

    async def lock_poll_loop(self) -> None:
        if not self.lock_cmd or not shutil.which(self.lock_cmd.split()[0]):
            return
        while not self._stop.is_set():
            out = (await _run(*self.lock_cmd.split())).strip().lower()
            if out in ("true", "false"):
                locked = out == "true"
                if locked != self.tracker.locked:
                    log.info("lock poll: locked=%s", locked)
                    self.tracker.set_locked(time.time(), locked)
            await asyncio.sleep(self.lock_interval)

    # ---- tick: flush + suspend detection --------------------------------
    async def tick_loop(self) -> None:
        last_wall, last_mono = time.time(), time.monotonic()
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), TICK)
            except TimeoutError:
                pass
            wall, mono = time.time(), time.monotonic()
            gap = (wall - last_wall) - (mono - last_mono)
            if gap > SUSPEND_GAP and not self.tracker.suspended and self.tracker.last_wake < last_wall:
                log.info("clock jumped %.0fs (suspend) -> not counting that time", gap)
                self.tracker.suspend(last_wall)
                self.tracker.wake(wall)
            if self.tracker.tick(wall):
                db.set_meta(self.conn, "heartbeat", str(wall))
            try:
                self._nudge_tick(wall)
            except Exception:                       # a nudge bug must never stop tracking
                log.exception("nudge tick failed")
            try:
                until = _meta_float(self.conn, "focus_until")
                self.dnd.sync(wall, until is not None and until > wall)
            except Exception:
                log.exception("Do Not Disturb sync failed")
            last_wall, last_mono = wall, mono

    # ---- main -----------------------------------------------------------
    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, self._stop.set)
        tasks = [asyncio.create_task(c) for c in
                 (self.niri_loop(), self.swayidle_loop(), self.lock_poll_loop(), self.tick_loop())]
        await self._stop.wait()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.tracker.close(time.time())
        log.info("stopped")


def main(db_file=None) -> None:
    conn = db.connect(db_file or cfgmod.db_path())
    n = db.close_dangling(conn)
    if n:
        log.info("closed %d dangling session(s) from a previous run", n)
    asyncio.run(Collector(conn).run())
