import json
import os
import stat
import time

import pytest
import yaml
from typer.testing import CliRunner

from timetrack import config as cfgmod
from timetrack import db
from timetrack.cli import app
from timetrack.relay import pairing
from timetrack.relay.client import RelayAuthError, RelayError
from timetrack.relay.crypto import b64u

URL = "https://relay.example"
OLD_ID = "ab" * 16
TOKEN = "Ab0_-" * 8 + "xyz"                         # 43 base64url characters
NEW_TOKEN = "N" * 43


@pytest.fixture(autouse=True)
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(pairing, "RELAY_FILE", tmp_path / "config" / "relay.yaml")
    monkeypatch.setattr(cfgmod, "DATA_DIR", tmp_path / "data")
    return tmp_path


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def config(**changes):
    values = {"relay_url": URL, "mailbox_id": OLD_ID, "token": TOKEN, "key": bytes(range(32)),
              "enroll_key": "enroll-secret"}
    return pairing.RelayConfig(**values | changes)


class FakeRelayServer:
    """Stands in for RelayClient as a client_factory; records what pair() asks for."""

    def __init__(self, delete_error=None, enroll_error=None, token=NEW_TOKEN):
        self.calls = []
        self.token = token
        self.delete_error, self.enroll_error = delete_error, enroll_error

    def __call__(self, base_url, mailbox_id="", token=""):
        server = self

        class Client:
            def enroll(self, enroll_key, new_id):
                server.calls.append(("enroll", base_url, enroll_key, new_id))
                if server.enroll_error:
                    raise server.enroll_error
                return server.token

            def delete_mailbox(self):
                server.calls.append(("delete", base_url, mailbox_id, token))
                if server.delete_error:
                    raise server.delete_error

        return Client()


def uri(body):
    return "tt1:" + b64u(body if isinstance(body, bytes) else json.dumps(body).encode())


GOOD = {"relay_url": URL, "mailbox_id": OLD_ID, "token": TOKEN, "key": b64u(bytes(32))}


# ---------------------------------------------------------------- URI
def test_uri_roundtrip():
    rc = config()
    text = pairing.pairing_uri(rc)
    assert text.startswith("tt1:") and "=" not in text
    assert pairing.parse_pairing_uri(text) == {
        "relay_url": URL, "mailbox_id": OLD_ID, "token": rc.token, "key": rc.key}
    assert len(pairing.parse_pairing_uri(text)["key"]) == 32
    assert rc.enroll_key not in text


@pytest.mark.parametrize("text", [
    "tt2:" + uri(GOOD)[4:],
    "tt1:",
    "tt1:not base64!",
    uri(GOOD) + "!",
    "tt1:A",
    uri(b"not json"),
    uri(b"\xff\xfe\xfd"),
    uri([1, 2]),
    uri({k: v for k, v in GOOD.items() if k != "token"}),
    uri(GOOD | {"token": 5}),
    uri(GOOD | {"token": ""}),
    uri(GOOD | {"relay_url": None}),
    uri(GOOD | {"relay_url": "http://relay.example"}),
    uri(GOOD | {"token": TOKEN[:-1]}),
    uri(GOOD | {"token": TOKEN + "A"}),
    uri(GOOD | {"token": TOKEN[:-1] + "="}),
    uri(GOOD | {"token": TOKEN[:-1] + "\n"}),
    uri(GOOD | {"mailbox_id": "AB" * 16}),
    uri(GOOD | {"mailbox_id": "ab" * 15}),
    uri(GOOD | {"key": b64u(bytes(31))}),
    uri(GOOD | {"key": b64u(bytes(33))}),
    uri(GOOD | {"key": b64u(bytes(32)) + "!!"}),
])
def test_bad_uri_rejected(text):
    with pytest.raises(ValueError):
        pairing.parse_pairing_uri(text)


# ---------------------------------------------------------------- relay.yaml
def test_load_without_file_is_none():
    assert pairing.load() is None


def test_save_load_roundtrip():
    pairing.save(config())
    assert pairing.load() == config()
    assert yaml.safe_load(pairing.RELAY_FILE.read_text())["key"] == b64u(config().key)


@pytest.mark.parametrize("old_mode", [None, 0o644])
def test_save_is_private(old_mode):
    if old_mode:
        pairing.RELAY_FILE.parent.mkdir(parents=True)
        pairing.RELAY_FILE.write_text("old")
        pairing.RELAY_FILE.chmod(old_mode)
    previous = os.umask(0)
    try:
        pairing.save(config())
    finally:
        os.umask(previous)
    assert stat.S_IMODE(pairing.RELAY_FILE.stat().st_mode) == 0o600
    assert list(pairing.RELAY_FILE.parent.iterdir()) == [pairing.RELAY_FILE]


def test_file_is_private_before_any_content_is_written(monkeypatch):
    """No window in which the secrets sit in a readable file."""
    modes = []
    real_replace = os.replace

    def spy(src, dst):
        modes.append(stat.S_IMODE(os.stat(src).st_mode))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    previous = os.umask(0)
    try:
        pairing.write_private(pairing.RELAY_FILE, b"secret")
    finally:
        os.umask(previous)
    assert modes == [0o600]


@pytest.mark.parametrize("text", [
    "token: [hidden-value", "- hidden-value", "", "relay_url: x\ntoken: hidden-value\n",
])
def test_load_rejects_bad_file_without_quoting_it(text):
    pairing.RELAY_FILE.parent.mkdir(parents=True)
    pairing.RELAY_FILE.write_text(text)
    with pytest.raises(ValueError) as e:
        pairing.load()
    assert "hidden" not in str(e.value)
    assert e.value.__cause__ is None
    assert str(pairing.RELAY_FILE) in str(e.value)


@pytest.mark.parametrize("field, value", [
    ("mailbox_id", "xyz"), ("key", "c2hvcnQ"), ("enroll_key", None), ("token", 7),
    ("token", "hidden-truncated"), ("token", "hidden+" + "A" * 36), ("relay_url", "http://hidden.example"),
])
def test_load_validates_fields(field, value):
    pairing.save(config())
    data = yaml.safe_load(pairing.RELAY_FILE.read_text()) | {field: value}
    pairing.RELAY_FILE.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match=field) as e:
        pairing.load()
    assert "hidden" not in str(e.value)


def test_repr_hides_secrets():
    rc = config()
    text = repr(rc)
    assert rc.token not in text and rc.enroll_key not in text and repr(rc.key) not in text


# ---------------------------------------------------------------- pair()
def test_first_pair_enrolls_and_saves(conn):
    server = FakeRelayServer()
    before = time.time()
    rc = pairing.pair(URL + "/", "enroll-secret", False, server, conn=conn)
    assert server.calls == [("enroll", URL, "enroll-secret", rc.mailbox_id)]
    assert (rc.relay_url, rc.token, rc.enroll_key, len(rc.key)) == (URL, NEW_TOKEN, "enroll-secret", 32)
    assert pairing.load() == rc
    assert before <= float(db.get_meta(conn, "relay_last_ok")) <= time.time()


@pytest.mark.parametrize("url, key, missing", [(None, "k", "relay URL"), (URL, None, "enroll key")])
def test_pair_without_url_or_enroll_key_fails(conn, url, key, missing):
    server = FakeRelayServer()
    with pytest.raises(ValueError, match=missing):
        pairing.pair(url, key, False, server, conn=conn)
    assert server.calls == [] and pairing.load() is None


def test_pair_reuses_existing(conn):
    pairing.save(config())
    db.set_meta(conn, "relay_last_seq", "7")

    def factory(*args):
        raise AssertionError("client factory called")

    assert pairing.pair(None, None, False, factory, conn=conn) == config()
    assert db.get_meta(conn, "relay_last_seq") == "7"


def test_pair_new_resets_seq_and_carry(conn):
    pairing.save(config())
    for key, value in [("relay_last_seq", "7"), ("relay_carry", "x"), ("relay_quarantined", "3,5"),
                       ("heartbeat", "1")]:
        db.set_meta(conn, key, value)
    server = FakeRelayServer()
    rc = pairing.pair(None, None, True, server, conn=conn)
    assert server.calls[0] == ("delete", URL, OLD_ID, config().token)
    assert server.calls[1] == ("enroll", URL, "enroll-secret", rc.mailbox_id)
    assert rc.mailbox_id != OLD_ID and rc.key != config().key
    assert pairing.load() == rc
    assert db.get_meta(conn, "relay_last_seq") == "0"
    assert db.get_meta(conn, "relay_carry") is None
    assert db.get_meta(conn, "relay_quarantined") is None
    assert db.get_meta(conn, "heartbeat") == "1"


def test_pair_new_moves_quarantine_aside(conn):
    pairing.save(config())
    quarantine = cfgmod.DATA_DIR / "relay-quarantine"
    (quarantine / ("cd" * 16)).mkdir(parents=True)
    (quarantine / ("cd" * 16) / "1.bin").write_bytes(b"older")
    (quarantine / "3.bin").write_bytes(b"three")
    (quarantine / "5.bin").write_bytes(b"five")
    pairing.pair(None, None, True, FakeRelayServer(), conn=conn)
    assert sorted(str(p.relative_to(quarantine)) for p in quarantine.rglob("*.bin")) == [
        f"{OLD_ID}/3.bin", f"{OLD_ID}/5.bin", f"{'cd' * 16}/1.bin"]
    assert (quarantine / OLD_ID / "3.bin").read_bytes() == b"three"


def test_pair_new_takes_a_new_url_and_enroll_key(conn):
    pairing.save(config())
    server = FakeRelayServer()
    rc = pairing.pair("https://other.example", "other-key", True, server, conn=conn)
    assert server.calls[0][:2] == ("delete", URL)                  # the old mailbox is where it was
    assert server.calls[1][:3] == ("enroll", "https://other.example", "other-key")
    assert (rc.relay_url, rc.enroll_key) == ("https://other.example", "other-key")


@pytest.mark.parametrize("error", [RelayAuthError("gone", 401), RelayError("gone", 404)])
def test_pair_new_ignores_an_already_deleted_mailbox(conn, error):
    pairing.save(config())
    rc = pairing.pair(None, None, True, FakeRelayServer(delete_error=error), conn=conn)
    assert rc.mailbox_id != OLD_ID


@pytest.mark.parametrize("fail", [
    {"delete_error": RelayError("down")}, {"delete_error": RelayError("boom", 500)},
    {"enroll_error": RelayAuthError("bad enroll key", 401)},
])
def test_pair_new_failure_keeps_local_state(conn, fail):
    pairing.save(config())
    db.set_meta(conn, "relay_last_seq", "7")
    with pytest.raises(RelayError):
        pairing.pair(None, None, True, FakeRelayServer(**fail), conn=conn)
    assert pairing.load() == config()
    assert db.get_meta(conn, "relay_last_seq") == "7"
    assert db.get_meta(conn, "relay_last_ok") is None


def test_fresh_mailbox_after_relay_yaml_was_removed_resets_seq(conn):
    """The new mailbox counts from 1 again; a stale relay_last_seq would drop its uploads."""
    db.set_meta(conn, "relay_last_seq", "7")
    quarantine = cfgmod.DATA_DIR / "relay-quarantine"
    quarantine.mkdir(parents=True)
    (quarantine / "3.bin").write_bytes(b"three")
    pairing.pair(URL, "k", False, FakeRelayServer(), conn=conn)
    assert db.get_meta(conn, "relay_last_seq") == "0"
    [moved] = quarantine.glob("unknown-mailbox-*/3.bin")
    assert moved.read_bytes() == b"three"


@pytest.mark.parametrize("token", ["hidden-junk", "A" * 44, "A" * 42 + "!", "", None, 5])
def test_pair_rejects_a_junk_token_from_enroll(conn, token):
    pairing.save(config())
    db.set_meta(conn, "relay_last_seq", "7")
    with pytest.raises(RelayError, match="token") as e:
        pairing.pair(None, None, True, FakeRelayServer(token=token), conn=conn)
    assert "hidden" not in str(e.value)
    assert pairing.load() == config()
    assert db.get_meta(conn, "relay_last_seq") == "7"


# ---------------------------------------------------------------- relay URL
@pytest.mark.parametrize("url", [
    "https://relay.example", "https://relay.example:8443/base", "http://localhost", "http://localhost:8787",
    "http://127.0.0.1:8787/",
])
def test_pair_accepts_https_and_local_http(conn, url):
    assert pairing.pair(url, "k", False, FakeRelayServer(), conn=conn).relay_url == url.rstrip("/")


@pytest.mark.parametrize("url", [
    "http://relay.example", "relay.example", "htps://relay.example", "ws://localhost:8787",
    "wss://relay.example", "https://", "https:///path", "https://relay.example:port",
    "http://localhost.example.com", "http://127.0.0.1.example.com", "http://localhost@example.com",
    "http://localhost:80@example.com", "http://127.0.0.2",
])
def test_pair_rejects_other_urls_before_any_request(conn, url):
    """Also with --new: a mistyped address must not delete the old mailbox first."""
    pairing.save(config())
    server = FakeRelayServer()
    with pytest.raises(ValueError, match="https://"):
        pairing.pair(url, None, True, server, conn=conn)
    assert server.calls == [] and pairing.load() == config()


# ---------------------------------------------------------------- `timetrack pair`
@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("TIMETRACK_DB", str(tmp_path / "cli.db"))
    return lambda *args: CliRunner().invoke(app, ["pair", *args])


def test_pair_command_shows_qr_and_uri_and_saves_png(cli):
    pairing.save(config())
    result = cli()
    assert result.exit_code == 0, result.output
    assert pairing.pairing_uri(config()) in result.output.splitlines()      # one unwrapped line
    assert "█" in result.output                                        # the QR code
    assert "enroll-secret" not in result.output
    png = cfgmod.DATA_DIR / "pair.png"
    assert png.read_bytes().startswith(b"\x89PNG")
    assert stat.S_IMODE(png.stat().st_mode) == 0o600


def test_pair_command_says_when_new_settings_are_ignored(cli):
    pairing.save(config())
    result = cli("--relay-url", "https://other.example")
    assert result.exit_code == 0
    assert "--new" in result.output


@pytest.mark.parametrize("args, message", [
    ((), "no relay URL"),
    (("--relay-url", URL), "no enroll key"),
    (("--relay-url", "http://relay.example", "--enroll-key", "hidden-value"), "https://"),
    # Nothing listens on port 9, so this is a real connection failure.
    (("--relay-url", "http://127.0.0.1:9", "--enroll-key", "hidden-value"), "relay request failed"),
])
def test_pair_command_reports_errors(cli, args, message):
    result = cli(*args)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "pair failed" in result.output and message in " ".join(result.output.split())
    assert "hidden-value" not in result.output
    assert not (cfgmod.DATA_DIR / "pair.png").exists()
