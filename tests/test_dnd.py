"""Laptop Do Not Disturb around focus sessions. A fake runner: noctalia is never called."""

import pytest

from timetrack import db
from timetrack.collector.dnd import PRIOR_KEY, STATUS, FocusDnd, set_argv


class Noctalia:
    def __init__(self, state="off", fail=False):
        self.state, self.fail, self.calls = state, fail, []

    def __call__(self, argv):
        self.calls.append(argv)
        if self.fail:
            return False, ""
        if argv == STATUS:
            return True, self.state + "\n"
        self.state = argv[-1]
        return True, ""


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def test_turns_dnd_on_for_the_session_and_restores_it(conn):
    n = Noctalia("off")
    d = FocusDnd(conn, n)
    d.sync(0, False)
    assert n.calls == []
    d.sync(5, True)
    assert n.state == "on" and db.get_meta(conn, PRIOR_KEY) == "off"
    calls = len(n.calls)
    d.sync(10, True)
    assert len(n.calls) == calls                     # nothing more while it runs
    d.sync(15, False)
    assert n.state == "off" and db.get_meta(conn, PRIOR_KEY) == ""
    assert n.calls[-1] == set_argv("off")


def test_dnd_already_on_is_left_on(conn):
    n = Noctalia("on")
    d = FocusDnd(conn, n)
    d.sync(0, True)
    d.sync(5, False)
    assert n.state == "on" and n.calls == [STATUS]


def test_restart_mid_session_keeps_the_users_state(conn):
    n = Noctalia("off")
    FocusDnd(conn, n).sync(0, True)
    assert n.state == "on"
    again = FocusDnd(conn, n)                        # collector restarted; DND reads "on" now
    again.sync(100, True)
    assert db.get_meta(conn, PRIOR_KEY) == "off"
    again.sync(200, False)
    assert n.state == "off"


def test_session_ended_while_the_collector_was_down_is_restored_at_start(conn):
    n = Noctalia("off")
    FocusDnd(conn, n).sync(0, True)
    FocusDnd(conn, n).sync(5000, False)
    assert n.state == "off" and db.get_meta(conn, PRIOR_KEY) == ""


def test_disabled_never_turns_it_on_but_still_restores(conn):
    n = Noctalia("off")
    FocusDnd(conn, n, enabled=False).sync(0, True)
    assert n.calls == []
    FocusDnd(conn, n).sync(0, True)
    FocusDnd(conn, n, enabled=False).sync(5, False)
    assert n.state == "off"


def test_unreadable_state_leaves_dnd_alone_and_retries_later(conn):
    n = Noctalia(fail=True)
    d = FocusDnd(conn, n)
    d.sync(0, True)
    d.sync(5, True)
    assert n.calls == [STATUS] and db.get_meta(conn, PRIOR_KEY) is None
    n.fail = False
    d.sync(61, True)
    assert n.state == "on"


def test_failed_restore_is_retried(conn):
    n = Noctalia("off")
    d = FocusDnd(conn, n)
    d.sync(0, True)
    n.fail = True
    d.sync(5, False)
    assert db.get_meta(conn, PRIOR_KEY) == "off"
    n.fail = False
    d.sync(10, False)
    assert db.get_meta(conn, PRIOR_KEY) == "off"     # waits for the retry time
    d.sync(70, False)
    assert n.state == "off" and db.get_meta(conn, PRIOR_KEY) == ""


def test_collector_reads_the_config_switch(conn, monkeypatch):
    from timetrack import config as cfgmod
    from timetrack.collector import daemon
    monkeypatch.setattr(daemon.shutil, "which", lambda name: "/usr/bin/" + name)
    cfg = cfgmod.config()
    assert cfg["focus"]["laptop_dnd"] is True
    assert daemon.Collector(conn, cfg).dnd.enabled is True
    assert daemon.Collector(conn, {**cfg, "focus": {"laptop_dnd": False}}).dnd.enabled is False
    monkeypatch.setattr(daemon.shutil, "which", lambda name: None)
    assert daemon.Collector(conn, cfg).dnd.enabled is False         # no noctalia installed


def test_user_turned_dnd_off_during_the_session_is_left_alone(conn):
    n = Noctalia("off")
    d = FocusDnd(conn, n)
    d.sync(0, True)
    assert d.held
    n.state = "off"                                  # the user switched it off themselves
    calls = len(n.calls)
    d.sync(10, False)
    assert STATUS in n.calls[calls:] and set_argv("off") not in n.calls[calls:]
    assert db.get_meta(conn, PRIOR_KEY) == "" and not d.held


def test_unreadable_status_at_the_end_retries_instead_of_guessing(conn):
    n = Noctalia("off")
    d = FocusDnd(conn, n)
    d.sync(0, True)
    n.fail = True
    d.sync(10, False)
    assert db.get_meta(conn, PRIOR_KEY) == "off"
    n.fail = False
    d.sync(100, False)
    assert n.state == "off" and db.get_meta(conn, PRIOR_KEY) == ""


def test_held_only_when_we_turned_it_on(conn):
    n = Noctalia("on")
    d = FocusDnd(conn, n)
    d.sync(0, True)
    assert not d.held
