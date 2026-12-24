"""Pairing with the relay: ~/.config/timetrack/relay.yaml and the `tt1:` URI the phone scans.

Both hold the data key. Error messages name fields but never quote values.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import secrets
import sqlite3
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx
import yaml

from .. import config as cfgmod
from .. import db
from .client import RelayAuthError, RelayClient, RelayError
from .crypto import b64u, unb64u

RELAY_FILE = cfgmod.CONFIG_DIR / "relay.yaml"
URI_PREFIX = "tt1:"
KEY_LEN = 32
_URI_FIELDS = ("relay_url", "mailbox_id", "token", "key")
_B64U = re.compile(r"[A-Za-z0-9_-]+")
_B64U_32 = re.compile(r"[A-Za-z0-9_-]{43}")             # 32 bytes: the shape of tokens and keys
_LOCAL_HTTP = re.compile(r"http://(localhost|127\.0\.0\.1)(:\d+)?(/\S*)?")   # local testing only


@dataclass
class RelayConfig:
    relay_url: str
    mailbox_id: str
    token: str = field(repr=False)
    key: bytes = field(repr=False)
    enroll_key: str = field(repr=False)


def load() -> RelayConfig | None:
    """The saved pairing, None if there is none. ValueError if the file is unusable."""
    try:
        text = RELAY_FILE.read_text()
    except FileNotFoundError:
        return None
    try:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            raise ValueError("not valid YAML") from None      # the YAML error quotes the file
        return RelayConfig(**_checked(data, (*_URI_FIELDS, "enroll_key")))
    except ValueError as e:
        raise ValueError(f"{RELAY_FILE}: {e}") from None


def save(rc: RelayConfig) -> None:
    write_private(RELAY_FILE, yaml.safe_dump(asdict(rc) | {"key": b64u(rc.key)}, sort_keys=False).encode())


def write_private(path: Path, data: bytes) -> None:
    """Atomically write a file that only the owner can ever read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")   # created 0600
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)                                   # whatever the umask
            f.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def pairing_uri(rc: RelayConfig) -> str:
    payload = {"relay_url": rc.relay_url, "mailbox_id": rc.mailbox_id, "token": rc.token, "key": b64u(rc.key)}
    return URI_PREFIX + b64u(json.dumps(payload, separators=(",", ":")).encode())


def parse_pairing_uri(uri: str) -> dict:
    """The four fields of a `tt1:` URI, with `key` as bytes."""
    body = uri.removeprefix(URI_PREFIX)
    if body == uri or not _B64U.fullmatch(body):
        raise ValueError("not a tt1: pairing URI")
    try:
        data = json.loads(unb64u(body))
    except ValueError:
        raise ValueError("pairing URI does not hold base64url JSON") from None
    return _checked(data, _URI_FIELDS)


def check_relay_url(url: str) -> None:
    """ValueError unless the address is https://, or plain http to this machine."""
    if _LOCAL_HTTP.fullmatch(url):
        return
    try:
        if url.startswith("https://") and httpx.URL(url).host:
            return
    except httpx.InvalidURL:
        pass
    raise ValueError("relay_url must start with https:// (http:// only for localhost or 127.0.0.1)")


def _checked(data: object, fields: tuple[str, ...]) -> dict:
    """The named fields, all non-empty strings and well formed, with the key decoded."""
    if not isinstance(data, dict):
        raise ValueError("expected a mapping of pairing fields")
    for name in fields:
        if not isinstance(data.get(name), str) or not data[name]:
            raise ValueError(f"missing or invalid {name}")
    check_relay_url(data["relay_url"])
    if not re.fullmatch(r"[0-9a-f]{32}", data["mailbox_id"]):
        raise ValueError("mailbox_id must be 32 lowercase hex characters")
    if not _B64U_32.fullmatch(data["token"]):
        raise ValueError("token must be 43 characters of base64url")
    # unb64u skips characters it does not know, so check the alphabet first.
    key = unb64u(data["key"]) if _B64U_32.fullmatch(data["key"]) else b""
    if len(key) != KEY_LEN:
        raise ValueError(f"key must be {KEY_LEN} bytes of unpadded base64url")
    return {name: data[name] for name in fields} | {"key": key}


def pair(relay_url: str | None, enroll_key: str | None, new: bool, client_factory=RelayClient, *,
         conn: sqlite3.Connection) -> RelayConfig:
    """Return the saved pairing, or create a mailbox (replacing the old one if `new`)."""
    old = load()
    if old and not new:
        return old
    url = (relay_url or (old.relay_url if old else "")).rstrip("/")
    enroll_key = enroll_key or (old.enroll_key if old else "")
    if not url:
        raise ValueError("no relay URL yet: pass --relay-url")
    check_relay_url(url)                        # before the old mailbox is touched
    if not enroll_key:
        raise ValueError("no enroll key yet: pass --enroll-key")

    if old:
        _delete_mailbox(client_factory(old.relay_url, old.mailbox_id, old.token))
    mailbox_id = secrets.token_hex(16)
    token = client_factory(url).enroll(enroll_key, mailbox_id)
    if not isinstance(token, str) or not _B64U_32.fullmatch(token):
        raise RelayError("relay sent a malformed token on enrolment")
    rc = RelayConfig(url, mailbox_id, token, os.urandom(KEY_LEN), enroll_key)
    # Before saving: the new mailbox must never be used with the old one's progress.
    with progress_lock():                       # a running relay service waits, then sees the new pairing
        _reset_progress(conn, old.mailbox_id if old else None)
        save(rc)
    db.set_meta(conn, "relay_last_ok", str(time.time()))
    return rc


@contextlib.contextmanager
def progress_lock():
    """Held while relay progress (last seq, carry, quarantine) is read or changed, by any process."""
    cfgmod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(cfgmod.DATA_DIR / "relay.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _delete_mailbox(client: RelayClient) -> None:
    try:
        client.delete_mailbox()
    except RelayAuthError:
        pass                                    # the relay no longer knows the token: already gone
    except RelayError as e:
        if e.status != 404:
            raise


def _reset_progress(conn: sqlite3.Connection, old_mailbox_id: str | None) -> None:
    """A new mailbox counts uploads from 1 again, so forget everything tied to the old seqs."""
    quarantine = cfgmod.DATA_DIR / "relay-quarantine"
    blobs = list(quarantine.glob("*.bin"))
    if blobs:
        aside = quarantine / (old_mailbox_id or f"unknown-mailbox-{time.time_ns()}")
        aside.mkdir(exist_ok=True)
        for blob in blobs:
            blob.replace(aside / blob.name)
    conn.execute("DELETE FROM meta WHERE key IN ('relay_carry', 'relay_quarantined')")
    db.set_meta(conn, "relay_last_seq", "0")
