import pytest

from timetrack import service

OLD = (service.PHONE_UNIT, service.PHONE_TIMER, service.BT_UNIT)


@pytest.fixture
def calls(tmp_path, monkeypatch):
    recorded = []

    class Done:
        returncode, stdout, stderr = 0, "active\n", ""

    def systemctl(*args):
        recorded.append(args)
        return Done()

    monkeypatch.setattr(service, "UNIT_DIR", tmp_path)
    monkeypatch.setattr(service, "_systemctl", systemctl)
    return recorded


def test_install_phone_writes_relay_unit_and_removes_old(tmp_path, calls):
    for name in OLD:
        (tmp_path / name).write_text("[Unit]\n")
    service.install(phone_timer=True)
    assert not any((tmp_path / name).exists() for name in OLD)
    unit = (tmp_path / service.RELAY_UNIT).read_text()
    assert "-m timetrack relay" in unit
    for line in ("Restart=on-failure", "RestartSec=30", "After=network-online.target", "WantedBy=default.target"):
        assert line in unit
    assert ("disable", "--now", *OLD) in calls
    enable = next(c for c in calls if c[:2] == ("enable", "--now"))
    assert service.RELAY_UNIT in enable and not set(OLD) & set(enable)


def test_install_without_phone_leaves_phone_units_alone(tmp_path, calls):
    (tmp_path / service.BT_UNIT).write_text("[Unit]\n")
    service.install(phone_timer=False)
    assert (tmp_path / service.BT_UNIT).exists()
    assert not (tmp_path / service.RELAY_UNIT).exists()


def test_uninstall_removes_relay_unit(tmp_path, calls):
    service.install(phone_timer=True)
    service.uninstall()
    assert not (tmp_path / service.RELAY_UNIT).exists()
    assert any(c[:2] == ("disable", "--now") and service.RELAY_UNIT in c for c in calls)
