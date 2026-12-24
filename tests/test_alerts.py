import json
import os
import time

import pytest
from typer.testing import CliRunner

from timetrack import config as cfgmod
from timetrack import db
from timetrack.cli import app
from timetrack.relay import pairing, service
from timetrack.relay.service import notify_send as real_notify_send      # before conftest silences it

H = 3600
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(pairing, "RELAY_FILE", tmp_path / "config" / "relay.yaml")
    monkeypatch.setattr(cfgmod, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


@pytest.fixture
def cfg():
    return cfgmod.config()


def paired(at: float = NOW - 100 * H) -> None:
    pairing.save(pairing.RelayConfig("https://relay.example", "ab" * 16, "T" * 43, bytes(32), "enroll"))
    os.utime(pairing.RELAY_FILE, (at, at))


def keys(alerts) -> list[str]:
    return [a.key for a in alerts]


def test_stale_after_24h(conn, cfg):
    paired()
    db.set_meta(conn, "relay_last_ok", str(NOW))
    db.set_meta(conn, "phone_last_sync", str(NOW - 23 * H))
    assert keys(service.alerts(conn, cfg, NOW)) == []
    db.set_meta(conn, "phone_last_sync", str(NOW - 25 * H))
    assert keys(service.alerts(conn, cfg, NOW)) == ["phone_stale"]


def test_never_synced_counts_from_pairing(conn, cfg):
    paired(at=NOW - 2 * H)
    assert keys(service.alerts(conn, cfg, NOW)) == []
    paired(at=NOW - 30 * H)
    assert keys(service.alerts(conn, cfg, NOW)) == ["phone_stale"]


def test_no_alerts_when_not_paired(conn, cfg):
    db.set_meta(conn, "phone_last_sync", str(NOW - 100 * H))
    db.set_meta(conn, "relay_last_ok", str(NOW - 100 * H))
    db.set_meta(conn, "relay_quarantined", "4")
    assert service.alerts(conn, cfg, NOW) == []


def test_relay_unreachable_after_6h(conn, cfg):
    paired()
    db.set_meta(conn, "phone_last_sync", str(NOW))
    db.set_meta(conn, "relay_last_ok", str(NOW - 5 * H))
    assert keys(service.alerts(conn, cfg, NOW)) == []
    db.set_meta(conn, "relay_last_ok", str(NOW - 7 * H))
    assert keys(service.alerts(conn, cfg, NOW)) == ["relay_unreachable"]


def test_quarantine_alert(conn, cfg):
    paired()
    db.set_meta(conn, "phone_last_sync", str(NOW))
    db.set_meta(conn, "relay_last_ok", str(NOW))
    db.set_meta(conn, "relay_quarantined", "2,5")
    [alert] = service.alerts(conn, cfg, NOW)
    assert alert.key == "quarantined" and "2" in alert.body and "relay retry" in alert.body


def test_notify_once_per_day(conn, cfg):
    paired()
    db.set_meta(conn, "relay_last_ok", str(NOW))
    sent = []
    notify = lambda title, body: sent.append(title)  # noqa: E731
    service.check_alerts(conn, cfg, NOW, notify)
    service.check_alerts(conn, cfg, NOW + 60, notify)
    assert len(sent) == 1
    db.set_meta(conn, "relay_last_ok", str(NOW + 24 * H))
    service.check_alerts(conn, cfg, NOW + 24 * H, notify)
    assert sent == ["No phone data", "No phone data"]


def test_missing_notify_send_does_not_raise(monkeypatch):
    monkeypatch.setenv("PATH", "")
    real_notify_send("title", "body")


def test_check_alerts_notifies_with_notify_send_by_default(conn, cfg, _no_desktop_notifications):
    paired()
    assert keys(service.check_alerts(conn, cfg, NOW)) == ["phone_stale"]
    assert _no_desktop_notifications == [("No phone data", service.alerts(conn, cfg, NOW)[0].body)]


def test_bar_shows_warning(conn):
    paired(at=time.time() - 100 * H)
    db.set_meta(conn, "phone_last_sync", str(time.time() - 30 * H))
    out = CliRunner().invoke(app, ["bar"])
    assert out.exit_code == 0, out.output
    bar = json.loads(out.output)
    assert bar["class"] == "warning" and bar["text"].startswith("⚠")


def test_bar_without_alerts(conn):
    out = CliRunner().invoke(app, ["bar"])
    assert json.loads(out.output)["class"] != "warning"


def test_status_shows_sync_lines(conn):
    paired(at=time.time() - 100 * H)
    db.set_meta(conn, "phone_last_sync", str(time.time() - 3 * H))
    db.set_meta(conn, "relay_last_ok", str(time.time() - 12))
    db.set_meta(conn, "relay_quarantined", "2,3")
    out = CliRunner().invoke(app, ["status"]).output
    assert "phone: last sync 3h" in out
    assert "relay: ok 12s ago" in out
    assert "quarantined blobs: 2 (run timetrack relay retry)" in out


def test_status_not_paired(conn):
    out = CliRunner().invoke(app, ["status"]).output
    assert "relay: not paired" in out


def test_status_unreachable(conn):
    paired(at=time.time() - 100 * H)
    db.set_meta(conn, "relay_last_ok", str(time.time() - 7 * H))
    assert "relay: unreachable for 7h" in CliRunner().invoke(app, ["status"]).output


def test_no_unreachable_alert_right_after_waking_up(conn, cfg):
    paired()
    db.set_meta(conn, "phone_last_sync", str(NOW))
    db.set_meta(conn, "relay_last_ok", str(NOW - 10 * H))      # laptop was off overnight
    assert keys(service.alerts(conn, cfg, NOW, awake_since=NOW - 60)) == []
    assert keys(service.alerts(conn, cfg, NOW, awake_since=NOW - 7 * H)) == ["relay_unreachable"]


def test_fresh_pairing_after_old_adb_sync_is_not_stale(conn, cfg):
    paired(at=NOW - 2 * H)
    db.set_meta(conn, "relay_last_ok", str(NOW))
    db.set_meta(conn, "phone_last_sync", str(NOW - 40 * 24 * H))   # last ADB sync, long ago
    assert keys(service.alerts(conn, cfg, NOW)) == []
