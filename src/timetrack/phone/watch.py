"""`timetrack phone-watch`: sync whenever the phone becomes reachable (USB or Wi-Fi).

Polls `adb devices` every few seconds (a few ms of CPU each). When a phone
appears it syncs immediately, re-syncs every `resync` seconds while it stays
connected, and sets up `adb reverse` so the phone's browser can open the
laptop dashboard at localhost. While no phone is connected it periodically
tries to reconnect a paired phone found by mDNS (wireless debugging).
"""

from __future__ import annotations

import logging
import time

from .. import config as cfgmod
from .. import db
from . import adb
from .sync import sync_adb

log = logging.getLogger("timetrack.phone")


class Watcher:
    def __init__(self, conn, cfg: dict | None = None, *, poll: float = 5.0, resync: float = 1800.0,
                 reconnect_every: float = 60.0, dashboard_port: int = 8501):
        self.conn, self.cfg = conn, cfg or cfgmod.config()
        self.poll, self.resync, self.reconnect_every = poll, resync, reconnect_every
        self.port = dashboard_port
        self.last_sync: dict[str, float] = {}
        self.connected: set[str] = set()
        self._last_reconnect = 0.0

    def step(self, now: float) -> None:
        try:
            live = set(adb.devices())
        except adb.AdbError as e:
            log.warning("adb: %s", e)
            return
        for gone in self.connected - live:
            log.info("phone disconnected: %s", gone)
        if not live and now - self._last_reconnect >= self.reconnect_every:
            self._last_reconnect = now
            self._reconnect()
            live = set(adb.devices())
        for serial in live:
            new = serial not in self.connected
            if new:
                log.info("phone connected: %s", serial)
                self._tunnel(serial)
            if new or now - self.last_sync.get(serial, 0) >= self.resync:
                self._sync(serial, now)
        self.connected = live

    def _reconnect(self) -> None:
        serial = self.cfg.get("phone", {}).get("adb_serial", "")
        targets = [serial] if serial and ":" in serial else []
        targets += adb.mdns_endpoints()
        for ep in targets:
            try:
                adb._adb("connect", ep, timeout=10)
            except adb.AdbError:
                continue

    def _tunnel(self, serial: str) -> None:
        try:
            adb._adb("-s", serial, "reverse", f"tcp:{self.port}", f"tcp:{self.port}")
        except adb.AdbError as e:
            log.warning("adb reverse failed: %s", e)

    def _sync(self, serial: str, now: float) -> None:
        cfg = {**self.cfg, "phone": {**self.cfg.get("phone", {}), "adb_serial": serial}}
        try:
            res = sync_adb(self.conn, cfg)
            log.info("synced %s: %d new sessions, %d events", res.device, res.new, res.events)
            self.last_sync[serial] = now
        except adb.AdbError as e:
            log.warning("sync failed: %s", e)
            self.last_sync[serial] = now - self.resync + 120     # retry in 2 min

    def run(self) -> None:
        while True:
            self.step(time.time())
            time.sleep(self.poll)


def main(db_file=None) -> None:
    Watcher(db.connect(db_file or cfgmod.db_path())).run()
