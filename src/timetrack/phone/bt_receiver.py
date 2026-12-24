"""Bluetooth receiver for the timetrack phone app (no ADB, no Wi-Fi needed).

The phone app buffers Android usage events and, when the paired laptop is in
range, opens an RFCOMM connection to this service and sends:

    {"v": 1, "token": "...", "device": "SM-S928B", "now": <ms>, "installed": {pkg: <ms>|null}}\\n
    time=<ms> type=ACTIVITY_RESUMED package=com.x class=com.x.Main\\n
    ...
    END\\n

i.e. the same key=value event lines as `dumpsys usagestats`, so the dumpsys
parser is reused as-is. We reply with one JSON line:

    {"ok": true, "new": 12, "events": 30, "keep_from": <ms>}

`keep_from` tells the phone which events it may delete: everything before it.
It's the start of a session that's still open at the end of the batch, so the
next batch can extend that session instead of losing its beginning.

The service is registered with BlueZ through the Profile1 D-Bus API (BlueZ
listens on the RFCOMM channel and hands us connected sockets). Bluetooth
bonding encrypts the link; the token makes sure only your phone app is accepted.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets
import socket
from pathlib import Path
from typing import BinaryIO

from .. import config as cfgmod
from .. import db
from .ingest import ingest_text, local_time, trailing_open  # noqa: F401  (trailing_open: part of this module's API)

log = logging.getLogger("timetrack.bt")

SERVICE_UUID = "6f1c2c5e-4b8e-4e7a-9a51-7d1f3b2a7c10"   # timetrack sync; same constant in the phone app
CHANNEL = 22
TOKEN_FILE = cfgmod.CONFIG_DIR / "phone_token"
MAX_BYTES = 64 * 2**20


def token(create: bool = False) -> str | None:
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    if not create:
        return None
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    t = secrets.token_hex(4).upper()           # 8 chars: easy to type on the phone once
    TOKEN_FILE.write_text(t + "\n")
    TOKEN_FILE.chmod(0o600)
    return t


def handle(rfile: BinaryIO, conn, expected_token: str, cfg: dict | None = None) -> dict:
    """Read one upload from the phone, store it, and return the reply."""
    cfg = cfg or cfgmod.config()
    header = json.loads(rfile.readline(65536) or b"{}")
    if not expected_token or not hmac.compare_digest(str(header.get("token", "")), expected_token):
        return {"ok": False, "error": "bad token: run `timetrack phone-pair` and enter the code in the app"}
    lines, size = [], 0
    while True:
        line = rfile.readline(65536)
        if not line or line.strip() == b"END":
            break
        size += len(line)
        if size > MAX_BYTES:
            return {"ok": False, "error": "upload too large"}
        lines.append(line.decode(errors="replace"))
    res = ingest_text(conn, json.dumps(_upload_header(header)) + "\n" + "".join(lines), cfg=cfg)
    log.info("phone %s: %d events -> %d new sessions, %d extended", header.get("device", "?"),
             res.events, res.new, res.updated)
    # no carry here: the phone keeps everything from keep_from and sends it again
    return {"ok": True, "new": res.new, "updated": res.updated, "events": res.events,
            "keep_from": res.keep_from_ms}


def _upload_header(header: dict) -> dict:
    """The Bluetooth header in the shared upload form, as forgiving as this receiver has always been."""
    now = float(header.get("now", 0))
    try:
        now_ms = int(now)
        local_time(now_ms)
    except (ValueError, OverflowError, OSError):
        now_ms = 0                                 # unusable clock: treat as unknown
    installed = (header.get("installed") or {}) if now_ms else {}
    if isinstance(installed, dict):
        installed = {p: int(ms) if ms and isinstance(ms, (int, float)) else ms or None
                     for p, ms in installed.items()}
    return {"v": 1, "now_ms": now_ms, "installed": installed}


def serve_socket(sock: socket.socket, db_path) -> None:
    """Handle one connected RFCOMM socket (runs in a worker thread)."""
    with sock:
        sock.settimeout(120)
        rfile, wfile = sock.makefile("rb"), sock.makefile("wb")
        try:
            reply = handle(rfile, db.connect(db_path), token() or "")
        except Exception as e:                       # never crash the service on one bad upload
            log.exception("upload failed")
            reply = {"ok": False, "error": str(e)}
        wfile.write((json.dumps(reply) + "\n").encode())
        wfile.flush()


async def run(db_path=None) -> None:
    from dbus_fast import BusType, Variant
    from dbus_fast.aio import MessageBus
    from dbus_fast.service import ServiceInterface, method

    db_path = db_path or cfgmod.db_path()
    loop = asyncio.get_running_loop()

    class Profile(ServiceInterface):
        def __init__(self):
            super().__init__("org.bluez.Profile1")

        @method()
        def Release(self):
            log.info("BlueZ released the profile")

        @method()
        def NewConnection(self, device: "o", fd: "h", properties: "a{sv}"):  # noqa: F821
            sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM,
                                 fileno=__import__("os").dup(fd))
            log.info("connection from %s", device)
            loop.run_in_executor(None, serve_socket, sock, db_path)

        @method()
        def RequestDisconnection(self, device: "o"):  # noqa: F821
            pass

    bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()
    path = "/dev/timetrack/profile"
    bus.export(path, Profile())
    intro = await bus.introspect("org.bluez", "/org/bluez")
    mgr = bus.get_proxy_object("org.bluez", "/org/bluez", intro).get_interface("org.bluez.ProfileManager1")
    await mgr.call_register_profile(path, SERVICE_UUID, {
        "Name": Variant("s", "timetrack sync"),
        "Role": Variant("s", "server"),
        "Channel": Variant("q", CHANNEL),
        "RequireAuthentication": Variant("b", True),
        "RequireAuthorization": Variant("b", False),
        "AutoConnect": Variant("b", False),
    })
    log.info("listening for the timetrack phone app over Bluetooth (RFCOMM channel %d)", CHANNEL)
    if not token():
        log.warning("no pairing code yet: run `timetrack phone-pair`")
    await bus.wait_for_disconnect()


def main(db_path=None) -> None:
    asyncio.run(run(db_path))


def adapter_address() -> str | None:
    path = Path("/sys/class/bluetooth")
    for hci in sorted(path.glob("hci*")) if path.exists() else []:
        try:
            import subprocess
            out = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                if line.startswith("Controller "):
                    return line.split()[1]
        except (OSError, subprocess.TimeoutExpired):
            return None
    return None
