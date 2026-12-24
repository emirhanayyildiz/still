"""The laptop side of relay sync: ingest the phone's uploads in order, publish the snapshot.

`run()` is the long-running service (systemd unit `timetrack-relay`). It keeps a WebSocket
open so a new upload or a refresh request from the phone is handled within seconds, falls
back to polling while disconnected, and republishes the snapshot every few minutes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import websockets

from .. import config as cfgmod
from .. import db
from ..phone.ingest import IngestError, ingest_text
from . import pairing, remote
from .client import RelayClient, RelayError
from .crypto import CryptoError, aad, open_gz, seal_gz
from .snapshot import build_snapshot

log = logging.getLogger(__name__)

PAGE = 50                     # the relay's maximum; it may send fewer
TICK_S = 10
SLEEP_JUMP_S = 120            # wall clock moved this much more than a tick: the laptop slept
STEADY_S = 60                 # a socket that stayed up this long resets the backoff
MAX_BACKOFF_S = 300.0
ALERT_EVERY_S = 600
DEFAULTS = {"stale_after_hours": 24, "unreachable_after_hours": 6, "publish_every_minutes": 15,
            "poll_seconds": 60}
_UNREADABLE = (CryptoError, IngestError, UnicodeDecodeError)


class NotPaired(Exception):
    """No relay.yaml yet."""


def settings(cfg: dict) -> dict:
    return DEFAULTS | (cfg.get("relay") or {})


def quarantine_dir() -> Path:
    return cfgmod.DATA_DIR / "relay-quarantine"


def next_backoff(prev: float) -> float:
    return min(max(1.0, prev * 2), MAX_BACKOFF_S)


def _set_meta(conn: sqlite3.Connection, **values: object) -> None:
    """Several meta keys in one transaction."""
    with conn:
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         [(k, str(v)) for k, v in values.items()])


def quarantined(conn: sqlite3.Connection) -> list[int]:
    raw = db.get_meta(conn, "relay_quarantined") or ""
    return [int(s) for s in raw.split(",") if s.strip().isdigit()]


def _publish_ack(client: RelayClient, rc: pairing.RelayConfig, through: int) -> None:
    body = json.dumps({"through_seq": through}).encode()
    client.put_down("ack", seal_gz(rc.key, aad(rc.mailbox_id, "down", "ack"), body))


def _read(rc: pairing.RelayConfig, seq: int, blob: bytes) -> str:
    return open_gz(rc.key, aad(rc.mailbox_id, "up", seq), blob).decode()


def process_pending(conn: sqlite3.Connection, client: RelayClient, rc: pairing.RelayConfig, cfg: dict) -> int:
    """Ingest every waiting upload, oldest first; returns how many were ingested.

    Each seq is recorded (with the carry) before it is acked and deleted, so a failure at any
    point leaves it to be deleted, not ingested twice, on the next call. A RelayError stops the
    batch and propagates.
    """
    with pairing.progress_lock():
        current = pairing.load()
        if current is None or current.mailbox_id != rc.mailbox_id:
            log.warning("pairing changed since this round started; skipping it")
            return 0
        return _process(conn, client, rc, cfg)


def _process(conn: sqlite3.Connection, client: RelayClient, rc: pairing.RelayConfig, cfg: dict) -> int:
    ingested, after, acked_again = 0, 0, False
    while True:
        items, more = client.list_up(after, PAGE)
        db.set_meta(conn, "relay_last_ok", str(time.time()))
        for seq, blob in items:
            last = int(db.get_meta(conn, "relay_last_seq") or 0)
            if seq <= last:
                # already ingested; its ack may have been lost, so publish it again first
                if not acked_again:
                    _publish_ack(client, rc, last)
                    acked_again = True
                client.delete_up(seq)
                continue
            carry = db.get_meta(conn, "relay_carry") or ""
            extra = {}
            try:
                carry = ingest_text(conn, _read(rc, seq, blob), carry=carry, cfg=cfg).carry
                ingested += 1
            except _UNREADABLE as e:
                # the reason is not logged: an IngestError can quote the upload
                log.warning("upload %d could not be read (%s); quarantined", seq, type(e).__name__)
                carry = ""            # its events are missing, so nothing open can be continued across it
                pairing.write_private(quarantine_dir() / f"{seq}.bin", blob)
                extra["relay_quarantined"] = ",".join(map(str, [*quarantined(conn), seq]))
            _set_meta(conn, relay_carry=carry, relay_last_seq=seq, **extra)
            _publish_ack(client, rc, seq)
            client.delete_up(seq)
        if not items or not more:
            return ingested
        after = items[-1][0]


def retry_quarantined(conn: sqlite3.Connection, rc: pairing.RelayConfig, cfg: dict) -> tuple[int, int]:
    """Ingest quarantined uploads again; returns (ingested, still failing).

    They are read on their own (no carry, no installed-apps replay) and never touch the
    current carry: they are older than what has been ingested since.
    """
    ok = failing = 0
    with pairing.progress_lock():
        files = [p for p in quarantine_dir().glob("*.bin") if p.stem.isdigit()]
        for path in sorted(files, key=lambda p: int(p.stem)):
            seq = int(path.stem)
            try:
                ingest_text(conn, _read(rc, seq, path.read_bytes()), cfg=cfg, installs=False)
            except _UNREADABLE as e:
                log.warning("quarantined upload %d still unreadable (%s)", seq, type(e).__name__)
                failing += 1
                continue
            path.unlink()
            db.set_meta(conn, "relay_quarantined", ",".join(str(s) for s in quarantined(conn) if s != seq))
            ok += 1
    return ok, failing


def publish_snapshot(conn: sqlite3.Connection, client: RelayClient, rc: pairing.RelayConfig, cfg: dict,
                     awake_since: float | None = None) -> None:
    snap = build_snapshot(conn, cfg)
    # the listener knows when the laptop woke; a manual refresh reuses what it last recorded
    if awake_since:
        db.set_meta(conn, "relay_awake_since", str(awake_since))
    else:
        awake_since = _meta_ts(conn, "relay_awake_since")
    snap["laptop"] = remote.status(conn, snap["generated_at"],
                                   awake_since_ms=int(awake_since * 1000) if awake_since else None)
    body = json.dumps(snap, separators=(",", ":")).encode()
    client.put_down("snapshot", seal_gz(rc.key, aad(rc.mailbox_id, "down", "snapshot"), body))
    now = time.time()
    _set_meta(conn, relay_last_publish=now, relay_last_ok=now)


def sync_round(db_path: Path | str, *, publish: bool = True, cfg: dict | None = None,
               awake_since: float | None = None) -> tuple[int, bool]:
    """One round with the saved pairing: (uploads ingested, snapshot published).

    Runs the phone's waiting commands first, so a lock or screen-off isn't held up by an ingest.
    Publishes when asked, or when a command ran or something new came in.
    """
    rc = pairing.load()
    if rc is None:
        raise NotPaired("not paired: run `timetrack pair`")
    cfg = cfg or cfgmod.config()
    conn = db.connect(db_path)
    client = RelayClient(rc.relay_url, rc.mailbox_id, rc.token)
    try:
        try:
            ran = remote.process_commands(conn, client, rc)
        except RelayError as e:
            log.warning("could not read commands: %s", e)
            ran = 0
        n = process_pending(conn, client, rc, cfg)
        publish = publish or n > 0 or ran > 0
        if publish:
            publish_snapshot(conn, client, rc, cfg, awake_since)
        return n, publish
    finally:
        client.close()
        conn.close()


@dataclass
class Alert:
    key: str
    title: str
    body: str


def _meta_ts(conn: sqlite3.Connection, key: str) -> float | None:
    try:
        return float(db.get_meta(conn, key))
    except (TypeError, ValueError):
        return None


def _hours(seconds: float) -> str:
    return f"{seconds / 3600:.0f} h"


def alerts(conn: sqlite3.Connection, cfg: dict, now: float, awake_since: float | None = None) -> list[Alert]:
    """What is wrong with phone sync right now; nothing until the phone has been paired.

    `awake_since` (wall time the service started or woke up) keeps time spent switched off
    or asleep from counting as the relay being unreachable.
    """
    try:
        paired_at = pairing.RELAY_FILE.stat().st_mtime
    except FileNotFoundError:
        return []
    rel = settings(cfg)
    out = []
    # count from the pairing at the earliest, so a fresh pairing gets a day before it is
    # "stale", even when an old ADB/Bluetooth sync left an older phone_last_sync
    last = _meta_ts(conn, "phone_last_sync")
    if now - max(last or 0, paired_at) > rel["stale_after_hours"] * 3600:
        since = f"for {_hours(now - last)}" if last else "since pairing"
        out.append(Alert("phone_stale", "No phone data",
                         f"Nothing from the phone {since}. Open the timetrack app on the phone."))
    ok = _meta_ts(conn, "relay_last_ok")
    if ok is not None and now - max(ok, awake_since or 0) > rel["unreachable_after_hours"] * 3600:
        out.append(Alert("relay_unreachable", "Relay unreachable",
                         f"The relay has not answered for {_hours(now - ok)}. Check the network or the relay."))
    stuck = quarantined(conn)
    if stuck:
        out.append(Alert("quarantined", "Phone uploads quarantined",
                         f"{len(stuck)} upload(s) could not be read (seq {', '.join(map(str, stuck[:5]))}). "
                         "Run `timetrack relay retry`."))
    return out


def notify_send(title: str, body: str) -> None:
    try:
        subprocess.run(["notify-send", "-a", "timetrack", title, body], check=False, timeout=10)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("could not show a notification: %s", e)


def check_alerts(conn: sqlite3.Connection, cfg: dict, now: float,
                 notify: Callable[[str, str], None] | None = None,
                 awake_since: float | None = None) -> list[Alert]:
    """Active alerts; each one is shown as a notification at most once a day (default: notify-send)."""
    notify = notify or notify_send
    active = alerts(conn, cfg, now, awake_since)
    today = date.fromtimestamp(now).isoformat()
    for a in active:
        if db.get_meta(conn, f"alert_sent_{a.key}") != today:
            log.warning("%s: %s", a.title, a.body)
            notify(a.title, a.body)
            db.set_meta(conn, f"alert_sent_{a.key}", today)
    return active


def _check_alerts_now(db_path: Path | str, cfg: dict, awake_since: float) -> None:
    conn = db.connect(db_path)
    try:
        check_alerts(conn, cfg, time.time(), awake_since=awake_since)
    finally:
        conn.close()


def _identity(rc: pairing.RelayConfig | None) -> tuple | None:
    return (rc.relay_url, rc.mailbox_id, rc.token) if rc else None


def _load_quietly() -> pairing.RelayConfig | None:
    try:
        return pairing.load()
    except ValueError as e:
        log.error("%s", e)
        return None


class _Service:
    def __init__(self, db_path: Path, cfg: dict):
        self.db_path, self.cfg, self.rel = db_path, cfg, settings(cfg)
        self.wake = asyncio.Event()
        self.publish_wanted = False
        self.ws = None
        self.paired_as: tuple | None = None
        self.last_publish = time.monotonic()
        self.last_alerts = -float("inf")
        self.awake_since = time.time()      # reset when the laptop wakes up

    def poke(self, publish: bool = True) -> None:
        self.publish_wanted |= publish
        self.wake.set()

    async def worker(self) -> None:
        """Runs rounds one at a time; pokes that arrive meanwhile fold into one more round."""
        while True:
            await self.wake.wait()
            self.wake.clear()
            publish, self.publish_wanted = self.publish_wanted, False
            try:
                n, published = await asyncio.to_thread(sync_round, self.db_path, publish=publish, cfg=self.cfg,
                                                       awake_since=self.awake_since)
            except NotPaired as e:
                log.warning("%s", e)
            except (RelayError, ValueError, OSError, sqlite3.Error) as e:
                log.warning("sync round failed: %s", e)
            except Exception:
                log.exception("sync round failed")
            else:
                if published:
                    self.last_publish = time.monotonic()
                if n:
                    log.info("ingested %d upload(s)", n)
            # after a round, so a laptop that just woke up is judged on fresh numbers
            if time.monotonic() - self.last_alerts >= ALERT_EVERY_S:
                self.last_alerts = time.monotonic()
                try:
                    await asyncio.to_thread(_check_alerts_now, self.db_path, self.cfg, self.awake_since)
                except Exception:
                    log.exception("could not check alerts")

    async def ticker(self) -> None:
        last_wall = time.time()
        last_poll = time.monotonic()
        while True:
            await asyncio.sleep(TICK_S)
            wall, mono = time.time(), time.monotonic()
            if wall - last_wall > TICK_S + SLEEP_JUMP_S:
                log.info("clock jumped %.0f s (resumed from sleep?): syncing now", wall - last_wall)
                self.awake_since = wall
                await self._drop_socket()
                self.poke()
            elif mono - self.last_publish >= self.rel["publish_every_minutes"] * 60:
                self.poke()
            elif self.ws is None and mono - last_poll >= self.rel["poll_seconds"]:
                last_poll = mono
                self.poke(publish=False)
            elif mono - self.last_alerts >= ALERT_EVERY_S:
                self.poke(publish=False)          # the worker checks alerts after the round
            if self.ws is not None and _identity(_load_quietly()) != self.paired_as:
                log.info("pairing changed: reconnecting")
                await self._drop_socket()
            last_wall = wall

    async def _drop_socket(self) -> None:
        if self.ws is not None:
            await self.ws.close()

    async def connect_loop(self) -> None:
        backoff = 0.0
        while True:
            rc = _load_quietly()
            if rc is None:
                log.warning("not paired: run `timetrack pair`")
                await asyncio.sleep(self.rel["poll_seconds"])
                continue
            client = RelayClient(rc.relay_url, rc.mailbox_id, rc.token)
            url = client.ws_url()
            client.close()
            connected_at = None
            try:
                async with websockets.connect(url, open_timeout=30,
                                              additional_headers={"Authorization": f"Bearer {rc.token}"}) as ws:
                    self.ws, self.paired_as, connected_at = ws, _identity(rc), time.monotonic()
                    log.info("connected to the relay")
                    self.poke()
                    async for _ in ws:            # {"t":"up"}, {"t":"refresh"} or {"t":"cmd"}: a round each
                        self.poke()
            except (OSError, TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.warning("relay socket: %s: %s", type(e).__name__, e)
            finally:
                self.ws = None
            if connected_at is not None and time.monotonic() - connected_at > STEADY_S:
                backoff = 0.0
            backoff = next_backoff(backoff)
            log.debug("reconnecting in %.0f s", backoff)
            await asyncio.sleep(backoff)


def configure_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    # both log request details at DEBUG, the WebSocket handshake with its bearer token included
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("websockets").setLevel(logging.INFO)


async def run(db_path: Path | str | None = None) -> None:
    cfg = cfgmod.config()
    svc = _Service(Path(db_path or cfgmod.db_path()), cfg)
    async with asyncio.TaskGroup() as tg:
        tg.create_task(svc.worker())
        tg.create_task(svc.ticker())
        tg.create_task(svc.connect_loop())
