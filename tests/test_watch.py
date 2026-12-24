from timetrack import db
from timetrack.phone import watch


def test_watcher_syncs_on_connect_and_every_resync(tmp_path, monkeypatch):
    devices = []
    synced, reversed_ = [], []
    monkeypatch.setattr(watch.adb, "devices", lambda: list(devices))
    monkeypatch.setattr(watch.adb, "mdns_endpoints", lambda: [])
    monkeypatch.setattr(watch.adb, "_adb", lambda *a, **k: reversed_.append(a) or "")

    class R:
        device, new, events = "phone", 1, 0
    monkeypatch.setattr(watch, "sync_adb", lambda conn, cfg: synced.append(cfg["phone"]["adb_serial"]) or R())
    w = watch.Watcher(db.connect(tmp_path / "t.db"), resync=1800)
    w.step(0)
    assert synced == []                      # no phone yet
    devices.append("RFX")
    w.step(10)
    w.step(20)
    assert synced == ["RFX"] and any("reverse" in a for a in reversed_)
    w.step(10 + 1800)
    assert synced == ["RFX", "RFX"]
    devices.clear()
    w.step(4000)
    devices.append("RFX")
    w.step(4010)                             # reconnect -> immediate sync
    assert len(synced) == 3
