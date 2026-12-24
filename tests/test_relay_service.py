import asyncio
import json

import pytest
from typer.testing import CliRunner

from fake_relay import FakeRelay
from timetrack import config as cfgmod
from timetrack import db
from timetrack.cli import app
from timetrack.relay import crypto, pairing, service
from timetrack.relay.client import RelayError

MAILBOX = "ab" * 16
KEY = bytes(range(32))
KEY_B = bytes(range(32, 64))
BASE_MS = 1793376000000
IG = "type={} package=com.instagram.android class=com.instagram.mainactivity.InstagramMainActivity"
WA = "type={} package=com.whatsapp class=com.whatsapp.HomeActivity"


@pytest.fixture(autouse=True)
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(pairing, "RELAY_FILE", tmp_path / "config" / "relay.yaml")
    monkeypatch.setattr(cfgmod, "DATA_DIR", tmp_path / "data")
    return tmp_path


@pytest.fixture
def rc():
    rc = pairing.RelayConfig("https://relay.example", MAILBOX, "T" * 43, KEY, "enroll")
    pairing.save(rc)
    return rc


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


@pytest.fixture
def cfg():
    return cfgmod.config()


def payload(lines, now_ms=None, installed=None) -> bytes:
    head = {"v": 1, "device": "test", "now_ms": now_ms or BASE_MS + 10_000_000, "installed": installed or {}}
    return (json.dumps(head) + "\n" + "\n".join(lines) + "\n").encode()


def instagram(i: int) -> list[str]:
    """One closed five-minute Instagram session, the i-th of a series an hour apart."""
    t = BASE_MS + i * 3_600_000
    return [f"time={t} " + IG.format("ACTIVITY_RESUMED"), f"time={t + 300_000} " + IG.format("ACTIVITY_PAUSED")]


def seal(seq: int, lines, key=KEY, **kw) -> bytes:
    return crypto.seal_gz(key, crypto.aad(MAILBOX, "up", seq), payload(lines, **kw))


def ack(relay: FakeRelay, key=KEY) -> dict:
    return json.loads(crypto.open_gz(key, crypto.aad(MAILBOX, "down", "ack"), relay.down["ack"]))


def sessions(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM sessions WHERE device = 'phone'").fetchone()[0]


def test_ingests_in_order_acks_and_deletes(conn, rc, cfg):
    relay = FakeRelay()
    for seq in (1, 2, 3):
        relay.put_up(seq, seal(seq, instagram(seq)))
    assert service.process_pending(conn, relay, rc, cfg) == 3
    assert relay.up == {}
    assert ack(relay) == {"through_seq": 3}
    assert db.get_meta(conn, "relay_last_seq") == "3"
    assert db.get_meta(conn, "relay_last_ok") is not None
    assert sessions(conn) == 3


def test_process_pending_pages_through_25_blobs(conn, rc, cfg):
    relay = FakeRelay(page_size=10)
    for seq in range(1, 26):
        relay.put_up(seq, seal(seq, instagram(seq)))
    assert service.process_pending(conn, relay, rc, cfg) == 25
    assert relay.up == {} and sessions(conn) == 25
    assert db.get_meta(conn, "relay_last_seq") == "25"


def test_carry_extends_a_session_across_blobs(conn, rc, cfg):
    relay = FakeRelay()
    t = BASE_MS
    relay.put_up(1, seal(1, [f"time={t} " + WA.format("ACTIVITY_RESUMED")], now_ms=t + 60_000))
    relay.put_up(2, seal(2, [f"time={t + 600_000} " + WA.format("ACTIVITY_PAUSED")], now_ms=t + 700_000))
    service.process_pending(conn, relay, rc, cfg)
    rows = conn.execute("SELECT end_ts - start_ts FROM sessions WHERE app_id = 'com.whatsapp'").fetchall()
    assert [round(r[0]) for r in rows] == [600]
    assert not db.get_meta(conn, "relay_carry")


def test_duplicate_old_seq_is_deleted_not_ingested(conn, rc, cfg):
    relay = FakeRelay()
    open_wa = [f"time={BASE_MS + 9 * 3_600_000} " + WA.format("ACTIVITY_RESUMED")]
    for seq in (1, 2):
        relay.put_up(seq, seal(seq, instagram(seq)))
    relay.put_up(3, seal(3, open_wa))
    service.process_pending(conn, relay, rc, cfg)
    carry = db.get_meta(conn, "relay_carry")
    assert carry
    before = sessions(conn)
    relay.put_up(2, seal(2, instagram(7)))           # a new Instagram session under an old seq
    assert service.process_pending(conn, relay, rc, cfg) == 0
    assert relay.up == {}
    assert sessions(conn) == before
    assert db.get_meta(conn, "relay_carry") == carry


def test_lost_ack_is_published_again(conn, rc, cfg):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1)))
    relay.fail_on_put_down = True
    with pytest.raises(RelayError):
        service.process_pending(conn, relay, rc, cfg)
    assert db.get_meta(conn, "relay_last_seq") == "1" and 1 in relay.up
    relay.fail_on_put_down = False
    assert service.process_pending(conn, relay, rc, cfg) == 0
    assert ack(relay) == {"through_seq": 1}
    assert relay.up == {} and sessions(conn) == 1


def test_bad_blob_is_quarantined_and_does_not_block(conn, rc, cfg):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1)))
    bad = seal(2, instagram(2), key=KEY_B)
    relay.put_up(2, bad)
    relay.put_up(3, seal(3, instagram(3)))
    assert service.process_pending(conn, relay, rc, cfg) == 2
    assert (service.quarantine_dir() / "2.bin").read_bytes() == bad
    assert ack(relay) == {"through_seq": 3}
    assert db.get_meta(conn, "relay_quarantined") == "2"
    assert relay.up == {}


@pytest.mark.parametrize("plaintext", [b"\xff\xfe not utf-8", b'{"v": 2}\n', b"no header"])
def test_undecodable_or_malformed_uploads_are_quarantined(conn, rc, cfg, plaintext):
    relay = FakeRelay()
    relay.put_up(1, crypto.seal_gz(KEY, crypto.aad(MAILBOX, "up", 1), plaintext))
    relay.put_up(2, seal(2, instagram(2)))
    assert service.process_pending(conn, relay, rc, cfg) == 1
    assert db.get_meta(conn, "relay_quarantined") == "1"


def test_network_error_stops_batch_without_quarantine(conn, rc, cfg):
    relay = FakeRelay()
    for seq in (1, 2, 3):
        relay.put_up(seq, seal(seq, instagram(seq)))
    relay.fail_on_delete_seq = 2
    with pytest.raises(RelayError):
        service.process_pending(conn, relay, rc, cfg)
    assert 1 not in relay.up and 3 in relay.up
    assert not service.quarantine_dir().exists() or not list(service.quarantine_dir().iterdir())
    assert not db.get_meta(conn, "relay_quarantined")
    relay.fail_on_delete_seq = None
    service.process_pending(conn, relay, rc, cfg)
    assert relay.up == {} and sessions(conn) == 3
    assert ack(relay) == {"through_seq": 3}


def test_list_error_propagates(conn, rc, cfg):
    relay = FakeRelay()
    relay.fail_on_list = True
    with pytest.raises(RelayError):
        service.process_pending(conn, relay, rc, cfg)
    assert db.get_meta(conn, "relay_last_ok") is None


def test_a_replaced_pairing_is_not_processed(conn, rc, cfg):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1)))
    pairing.save(pairing.RelayConfig(rc.relay_url, "cd" * 16, rc.token, KEY, "enroll"))   # pair --new ran
    assert service.process_pending(conn, relay, rc, cfg) == 0
    assert 1 in relay.up and db.get_meta(conn, "relay_last_seq") is None


def test_retry_quarantined_reingests_after_fix(conn, rc, cfg):
    relay = FakeRelay()
    open_wa = [f"time={BASE_MS + 9 * 3_600_000} " + WA.format("ACTIVITY_RESUMED")]
    relay.put_up(1, seal(1, instagram(1), key=KEY_B))
    relay.put_up(2, seal(2, open_wa))
    service.process_pending(conn, relay, rc, cfg)
    carry = db.get_meta(conn, "relay_carry")
    assert service.retry_quarantined(conn, rc, cfg) == (0, 1)
    rc.key = KEY_B
    assert service.retry_quarantined(conn, rc, cfg) == (1, 0)
    assert not (service.quarantine_dir() / "1.bin").exists()
    assert not db.get_meta(conn, "relay_quarantined")
    assert db.get_meta(conn, "relay_carry") == carry
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE app_id = 'com.instagram.android'").fetchone()[0] == 1


def test_retry_skips_install_replay(conn, rc, cfg):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1), key=KEY_B, installed={"com.example": BASE_MS}))
    service.process_pending(conn, relay, rc, cfg)
    rc.key = KEY_B
    assert service.retry_quarantined(conn, rc, cfg) == (1, 0)
    assert conn.execute("SELECT COUNT(*) FROM phone_events WHERE kind IN ('install', 'uninstall')").fetchone()[0] == 0


def test_publish_snapshot_roundtrip(conn, rc, cfg):
    relay = FakeRelay()
    service.publish_snapshot(conn, relay, rc, cfg)
    snap = json.loads(crypto.open_gz(KEY, crypto.aad(MAILBOX, "down", "snapshot"), relay.down["snapshot"]))
    assert snap["schema"] == 1
    assert db.get_meta(conn, "relay_last_publish") is not None


def test_next_backoff():
    assert [service.next_backoff(p) for p in (0, 1, 200, 300)] == [1, 2, 300, 300]


def test_refresh_command(conn, rc, monkeypatch, tmp_path):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1)))
    monkeypatch.setattr(service, "RelayClient", lambda *a, **k: relay)
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")
    r = CliRunner().invoke(app, ["refresh"])
    assert r.exit_code == 0, r.output
    assert "1 upload" in r.output and "snapshot" in r.output
    assert "snapshot" in relay.down


def test_refresh_command_reports_errors(rc, monkeypatch, tmp_path):
    relay = FakeRelay()
    relay.fail_on_list = True
    monkeypatch.setattr(service, "RelayClient", lambda *a, **k: relay)
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")
    r = CliRunner().invoke(app, ["refresh"])
    assert r.exit_code == 1 and "refresh failed" in r.output


def test_refresh_command_when_not_paired(monkeypatch, tmp_path):
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")
    r = CliRunner().invoke(app, ["refresh"])
    assert r.exit_code == 1 and "not paired" in r.output


def test_relay_retry_command(conn, rc, cfg, monkeypatch, tmp_path):
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1), key=KEY_B))
    service.process_pending(conn, relay, rc, cfg)
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")
    r = CliRunner().invoke(app, ["relay", "retry"])
    assert r.exit_code == 0 and "0 re-ingested, 1 still failing" in r.output


def test_run_ingests_when_the_socket_says_up(conn, rc, monkeypatch, tmp_path, _no_desktop_notifications):
    from websockets.asyncio.server import serve

    import os
    import time
    paired_at = time.time() - 100 * 3600                 # paired long ago, so stale phone data alerts
    os.utime(pairing.RELAY_FILE, (paired_at, paired_at))
    relay = FakeRelay()
    monkeypatch.setattr(service, "RelayClient", lambda *a, **k: relay)

    async def main():
        async def handler(ws):
            relay.put_up(1, seal(1, instagram(1)))
            await ws.send(json.dumps({"t": "up", "seq": 1}))
            await ws.wait_closed()

        async with serve(handler, "127.0.0.1", 0) as server:
            relay.base_url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            task = asyncio.create_task(service.run(tmp_path / "t.db"))
            for _ in range(200):
                await asyncio.sleep(0.05)
                if not relay.up and "snapshot" in relay.down and "ack" in relay.down:
                    break
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(main())
    assert relay.up == {} and ack(relay) == {"through_seq": 1} and sessions(conn) == 1
    # the round's phone data is from 2026-10, so the alert check after it finds it stale
    assert [title for title, _ in _no_desktop_notifications] == ["No phone data"]


def test_fake_phone_script_uploads_an_ingestible_blob(conn, rc, cfg, monkeypatch):
    import importlib.util
    import pathlib
    import sys

    path = pathlib.Path(__file__).parent.parent / "scripts" / "fake_phone.py"
    spec = importlib.util.spec_from_file_location("fake_phone", path)
    fake_phone = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fake_phone)
    relay = FakeRelay()
    relay.put_up(1, seal(1, instagram(1)))
    service.process_pending(conn, relay, rc, cfg)        # acked through 1
    monkeypatch.setattr(fake_phone, "RelayClient", lambda *a, **k: relay)
    monkeypatch.setattr(sys, "argv", ["fake_phone.py"])
    assert fake_phone.main() == 0
    assert list(relay.up) == [2]
    assert service.process_pending(conn, relay, rc, cfg) == 1


def test_quarantined_blob_breaks_the_carry(conn, rc, cfg):
    relay = FakeRelay()
    t = BASE_MS
    relay.put_up(1, seal(1, [f"time={t} " + WA.format("ACTIVITY_RESUMED")], now_ms=t + 30_000))
    relay.put_up(2, seal(2, [f"time={t + 60_000} " + WA.format("ACTIVITY_PAUSED")], key=KEY_B, now_ms=t + 70_000))
    relay.put_up(3, seal(3, [f"time={t + 5 * 3_600_000} " + IG.format("ACTIVITY_RESUMED"),
                             f"time={t + 5 * 3_600_000 + 300_000} " + IG.format("ACTIVITY_PAUSED")],
                         now_ms=t + 6 * 3_600_000))
    service.process_pending(conn, relay, rc, cfg)
    longest = conn.execute("SELECT MAX(end_ts - start_ts) FROM sessions WHERE app_id = 'com.whatsapp'").fetchone()[0]
    assert longest < 3600                                # no phantom 5-hour WhatsApp session
    assert not db.get_meta(conn, "relay_carry")


def test_verbose_logging_hides_the_websocket_handshake():
    import logging
    service.configure_logging(verbose=True)
    assert logging.getLogger("websockets").getEffectiveLevel() >= logging.INFO
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_round_runs_phone_commands_first_and_publishes_laptop_status(rc, conn, cfg, monkeypatch, tmp_path):
    import time as _t

    from timetrack.relay import remote
    ran = []
    monkeypatch.setattr(remote, "default_runner", lambda argv, stdin=None: (ran.append(argv), (True, ""))[1])
    relay = FakeRelay(MAILBOX)
    body = json.dumps({"v": 1, "cmd": "screen_off", "args": {}, "sent_ms": int(_t.time() * 1000)}).encode()
    relay.cmd[7] = crypto.seal_gz(KEY, crypto.aad(MAILBOX, "cmd", 7), body)
    monkeypatch.setattr(service, "RelayClient", lambda *a, **k: relay)
    _, published = service.sync_round(tmp_path / "t.db", publish=False, cfg=cfg)
    assert published is True
    assert ["niri", "msg", "action", "power-off-monitors"] in ran
    snap = json.loads(crypto.open_gz(KEY, crypto.aad(MAILBOX, "down", "snapshot"), relay.down["snapshot"]))
    assert snap["laptop"]["screen"] == "off"
    assert relay.cmd == {}


def test_awake_since_survives_a_manual_refresh(rc, conn, cfg, monkeypatch, tmp_path):
    relay = FakeRelay(MAILBOX)
    monkeypatch.setattr(service, "RelayClient", lambda *a, **k: relay)
    service.sync_round(tmp_path / "t.db", cfg=cfg, awake_since=1_797_000_000.0)
    service.sync_round(tmp_path / "t.db", cfg=cfg)            # `timetrack refresh` knows no wake time
    snap = json.loads(crypto.open_gz(KEY, crypto.aad(MAILBOX, "down", "snapshot"), relay.down["snapshot"]))
    assert snap["laptop"]["awake_since"] == 1_797_000_000_000
