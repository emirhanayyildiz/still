"""Commands from the phone (relay /cmd/) and the laptop status in the snapshot. Nothing really runs."""

import json

import pytest
from fake_relay import FakeRelay

from timetrack import db
from timetrack.relay import crypto, pairing, remote

MAILBOX = "ab" * 16
KEY = bytes(range(32))
NOW_MS = 1_797_100_000_000


class Runner:
    """Records argv/stdin; answers from `outputs` (argv[0] → (ok, stdout))."""

    def __init__(self, outputs=None, fail=()):
        self.calls: list[tuple[list[str], str | None]] = []
        self.outputs = outputs or {}
        self.fail = set(fail)

    def __call__(self, argv, stdin=None):
        self.calls.append((list(argv), stdin))
        if argv[0] in self.fail:
            return False, ""
        return self.outputs.get(argv[0], (True, ""))


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


@pytest.fixture
def rc():
    return pairing.RelayConfig("https://relay.example", MAILBOX, "T" * 43, KEY, "enroll")


def cmd(name, args=None, sent_ms=NOW_MS):
    return {"v": 1, "cmd": name, "args": args or {}, "sent_ms": sent_ms}


def blob(seq, body: dict, key=KEY) -> bytes:
    return crypto.seal_gz(key, crypto.aad(MAILBOX, "cmd", seq), json.dumps(body).encode())


@pytest.mark.parametrize("name,args,argv", [
    ("screen_off", {}, ["niri", "msg", "action", "power-off-monitors"]),
    ("screen_on", {}, ["niri", "msg", "action", "power-on-monitors"]),
    ("lock", {}, ["noctalia", "msg", "session", "lock"]),
    ("sleep", {}, ["systemctl", "suspend"]),
    ("media", {"action": "play_pause"}, ["playerctl", "play-pause"]),
    ("media", {"action": "next"}, ["playerctl", "next"]),
    ("media", {"action": "previous"}, ["playerctl", "previous"]),
    ("volume", {"action": "up"}, ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%+"]),
    ("volume", {"action": "down"}, ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"]),
    ("volume", {"action": "mute"}, ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]),
])
def test_each_command_runs_its_fixed_argv(conn, name, args, argv):
    run = Runner()
    assert remote.handle(conn, 1, cmd(name, args), NOW_MS, run) is True
    assert run.calls == [(argv, None)]
    last = json.loads(db.get_meta(conn, "remote_last_cmd"))
    assert last == {"cmd": name, "ok": True, "at": NOW_MS}


def test_send_text_copies_it_and_notifies(conn):
    run = Runner()
    remote.handle(conn, 1, cmd("send", {"text": "hello; rm -rf ~"}), NOW_MS, run)
    assert run.calls[0] == (["wl-copy"], "hello; rm -rf ~")
    assert run.calls[1][0][:3] == ["notify-send", "-a", "timetrack"]
    assert all(c[0][0] != "xdg-open" for c in run.calls)


def test_send_link_also_opens_it(conn):
    run = Runner()
    remote.handle(conn, 1, cmd("send", {"text": " https://example.com/a?b=1 "}), NOW_MS, run)
    assert (["xdg-open", "https://example.com/a?b=1"], None) in run.calls


@pytest.mark.parametrize("text", ["javascript:alert(1)", "file:///etc/passwd", "-x https://a.b", "https://a.b c"])
def test_send_never_opens_anything_but_a_plain_web_link(conn, text):
    run = Runner()
    remote.handle(conn, 1, cmd("send", {"text": text}), NOW_MS, run)
    assert all(c[0][0] != "xdg-open" for c in run.calls)


@pytest.mark.parametrize("body", [
    cmd("rm"), cmd("media", {"action": "explode"}), cmd("volume", {}), cmd("send", {"text": ""}),
    cmd("send", {"text": "x" * 10_001}), cmd("send", {"text": 5}), {"v": 1, "cmd": "lock"},
])
def test_bad_commands_run_nothing(conn, body):
    run = Runner()
    assert remote.handle(conn, 1, body, NOW_MS, run) is False
    assert run.calls == []


def test_replayed_or_older_seq_is_ignored(conn):
    run = Runner()
    remote.handle(conn, 10, cmd("lock"), NOW_MS, run)
    assert remote.handle(conn, 10, cmd("lock"), NOW_MS, run) is False
    assert remote.handle(conn, 9, cmd("screen_off"), NOW_MS, run) is False
    assert len(run.calls) == 1


def test_stale_command_is_dropped(conn):
    """A lock sent while the laptop slept must not fire when it wakes up."""
    run = Runner()
    assert remote.handle(conn, 1, cmd("lock", sent_ms=NOW_MS - 121_000), NOW_MS, run) is False
    assert run.calls == []
    assert remote.handle(conn, 2, cmd("lock", sent_ms=NOW_MS - 60_000), NOW_MS, run) is True


def test_missing_tool_is_recorded_not_raised(conn):
    remote.handle(conn, 1, cmd("media", {"action": "next"}), NOW_MS, Runner(fail={"playerctl"}))
    assert json.loads(db.get_meta(conn, "remote_last_cmd"))["ok"] is False


def test_process_commands_reads_runs_and_deletes(conn, rc):
    relay = FakeRelay(MAILBOX)
    relay.cmd = {5: blob(5, cmd("screen_off")), 6: b"\x01garbage", 7: blob(7, cmd("lock"), key=bytes(32))}
    run = Runner()
    assert remote.process_commands(conn, relay, rc, run, now_ms=NOW_MS) == 1
    assert run.calls == [(["niri", "msg", "action", "power-off-monitors"], None)]
    assert relay.cmd == {}


def test_status_reports_battery_screen_lock_media_and_clipboard_only_briefly(conn, tmp_path):
    bat = tmp_path / "ps" / "BAT1"
    bat.mkdir(parents=True)
    (bat / "capacity").write_text("64\n")
    (bat / "status").write_text("Charging\n")
    run = Runner(outputs={"playerctl": (True, "Playing\tDaft Punk\tAround the World\n"),
                          "wl-paste": (True, "secret text")})
    remote.handle(conn, 1, cmd("screen_off"), NOW_MS, run)
    remote.handle(conn, 2, cmd("lock"), NOW_MS, run)
    remote.handle(conn, 3, cmd("clip_get"), NOW_MS, run)
    st = remote.status(conn, NOW_MS + 1000, run, power_dir=tmp_path / "ps", awake_since_ms=NOW_MS - 3_600_000)
    assert st["battery"] == 64 and st["charging"] is True
    assert st["screen"] == "off" and st["locked_at"] == NOW_MS
    assert st["media"] == {"title": "Around the World", "artist": "Daft Punk", "playing": True}
    assert st["clipboard"] == {"text": "secret text", "at": NOW_MS}
    assert st["awake_since"] == NOW_MS - 3_600_000
    assert st["last_cmd"]["cmd"] == "clip_get"
    later = remote.status(conn, NOW_MS + 121_000, run, power_dir=tmp_path / "ps")
    assert later["clipboard"] is None


def test_status_without_battery_or_player(conn, tmp_path):
    st = remote.status(conn, NOW_MS, Runner(fail={"playerctl"}), power_dir=tmp_path / "none")
    assert st["battery"] is None and st["charging"] is None and st["media"] is None
    assert st["screen"] is None and st["locked_at"] is None and st["clipboard"] is None


def test_screen_on_clears_the_lock_mark_only_when_unlocked_elsewhere(conn):
    run = Runner()
    remote.handle(conn, 1, cmd("screen_off"), NOW_MS, run)
    remote.handle(conn, 2, cmd("screen_on"), NOW_MS + 1, run)
    assert remote.status(conn, NOW_MS + 2, run, power_dir=None)["screen"] == "on"


# ---- focus and "later" commands: DB writes only ------------------------------------------------
def meta(conn, key):
    return db.get_meta(conn, key)


def test_focus_start_sets_the_session_and_notifies(conn):
    run = Runner()
    assert remote.handle(conn, 1, cmd("focus_start", {"minutes": 50}), NOW_MS, run) is True
    now = NOW_MS / 1000
    assert float(meta(conn, "focus_started")) == now
    assert float(meta(conn, "focus_until")) == now + 50 * 60
    assert meta(conn, "focus_source") == "phone"
    assert run.calls == [(["notify-send", "-a", "timetrack", "Focus session",
                           "Focus: 50 min, started from your phone"], None)]
    assert json.loads(meta(conn, "remote_last_cmd")) == {"cmd": "focus_start", "ok": True, "at": NOW_MS}


def test_focus_stop_clears_until_and_keeps_the_stop_time(conn):
    remote.handle(conn, 1, cmd("focus_start", {"minutes": 25}), NOW_MS, Runner())
    run = Runner()
    assert remote.handle(conn, 2, cmd("focus_stop", sent_ms=NOW_MS + 60_000), NOW_MS + 60_000, run) is True
    assert meta(conn, "focus_until") == ""
    assert float(meta(conn, "focus_stopped_at")) == NOW_MS / 1000 + 60
    assert run.calls == []
    # a new session forgets the old stop
    remote.handle(conn, 3, cmd("focus_start", {"minutes": 25}, sent_ms=NOW_MS + 90_000), NOW_MS + 90_000, Runner())
    assert meta(conn, "focus_stopped_at") == ""


def test_later_add_and_done(conn):
    run = Runner()
    text = "https://example.com/read-me; rm -rf ~"
    assert remote.handle(conn, 1, cmd("later_add", {"text": text}), NOW_MS, run) is True
    (row,) = db.later_waiting(conn)
    assert row["text"] == text and row["added_at"] == NOW_MS / 1000
    assert run.calls == [(["notify-send", "-a", "timetrack", "Saved for later", text], None)]
    assert remote.handle(conn, 2, cmd("later_done", {"id": row["id"]}), NOW_MS, Runner()) is True
    assert db.later_waiting(conn) == []
    assert json.loads(meta(conn, "remote_last_cmd"))["ok"] is True
    remote.handle(conn, 3, cmd("later_done", {"id": 999}), NOW_MS, Runner())
    assert json.loads(meta(conn, "remote_last_cmd")) == {"cmd": "later_done", "ok": False, "at": NOW_MS}


def test_later_add_previews_long_text(conn):
    run = Runner()
    remote.handle(conn, 1, cmd("later_add", {"text": "x" * 5000}), NOW_MS, run)
    assert run.calls[0][0][-1] == "x" * 120
    assert len(db.later_waiting(conn)[0]["text"]) == 5000


@pytest.mark.parametrize("body", [
    cmd("focus_start", {}), cmd("focus_start", {"minutes": 4}), cmd("focus_start", {"minutes": 181}),
    cmd("focus_start", {"minutes": True}), cmd("focus_start", {"minutes": 25.0}),
    cmd("focus_start", {"minutes": "25"}), {"v": 1, "cmd": "focus_start", "args": [25], "sent_ms": NOW_MS},
    cmd("later_add", {"text": ""}), cmd("later_add", {"text": "   "}), cmd("later_add", {"text": "x" * 10_001}),
    cmd("later_add", {"text": 7}), cmd("later_done", {}), cmd("later_done", {"id": "3"}),
    cmd("later_done", {"id": True}), cmd("later_done", {"id": 1.0}),
])
def test_bad_db_commands_write_nothing(conn, body):
    run = Runner()
    assert remote.handle(conn, 1, body, NOW_MS, run) is False
    assert run.calls == []
    assert meta(conn, "focus_until") is None and db.later_count(conn) == 0
    assert meta(conn, "remote_last_cmd") is None


def test_db_commands_keep_replay_and_freshness_rules(conn):
    assert remote.handle(conn, 5, cmd("later_add", {"text": "a"}), NOW_MS, Runner()) is True
    assert remote.handle(conn, 5, cmd("later_add", {"text": "a"}), NOW_MS, Runner()) is False
    assert remote.handle(conn, 6, cmd("focus_start", {"minutes": 50}, sent_ms=NOW_MS - 121_000),
                         NOW_MS, Runner()) is False
    assert db.later_count(conn) == 1 and meta(conn, "focus_until") is None


def test_focus_bounds_are_accepted(conn):
    assert remote.handle(conn, 1, cmd("focus_start", {"minutes": 5}), NOW_MS, Runner()) is True
    assert remote.handle(conn, 2, cmd("focus_start", {"minutes": 180}), NOW_MS, Runner()) is True
    assert float(meta(conn, "focus_until")) == NOW_MS / 1000 + 180 * 60


def test_focus_stop_after_the_session_ended_keeps_its_end(conn):
    remote.handle(conn, 1, cmd("focus_start", {"minutes": 5}), NOW_MS, Runner())
    late = NOW_MS + 6 * 60_000
    assert remote.handle(conn, 2, cmd("focus_stop", sent_ms=late), late, Runner()) is True
    assert float(meta(conn, "focus_until")) == NOW_MS / 1000 + 300
    assert meta(conn, "focus_stopped_at") == ""
    db.set_meta(conn, "focus_until", "garbage")
    assert remote.stop_focus(conn, late / 1000) is False
    assert meta(conn, "focus_until") == ""


def test_chill_start_and_stop_set_and_clear_the_quiet_time(conn):
    run = Runner()
    assert remote.handle(conn, 1, cmd("chill_start", {"minutes": 60}), NOW_MS, run) is True
    assert float(meta(conn, "chill_until")) == NOW_MS / 1000 + 60 * 60
    assert run.calls == []        # chilling is quiet: no notification
    assert remote.handle(conn, 2, cmd("chill_stop", sent_ms=NOW_MS + 1000), NOW_MS + 1000, Runner()) is True
    assert meta(conn, "chill_until") == ""


@pytest.mark.parametrize("minutes", [0, 4, 241, "60", True, None])
def test_chill_start_refuses_bad_lengths(conn, minutes):
    assert remote.handle(conn, 1, cmd("chill_start", {"minutes": minutes}), NOW_MS, Runner()) is False
    assert not meta(conn, "chill_until")


def test_chill_and_focus_end_each_other(conn):
    remote.handle(conn, 1, cmd("focus_start", {"minutes": 50}), NOW_MS, Runner())
    remote.handle(conn, 2, cmd("chill_start", {"minutes": 30}, sent_ms=NOW_MS + 1000), NOW_MS + 1000, Runner())
    assert meta(conn, "focus_until") == ""            # chilling ends the laptop's session
    remote.handle(conn, 3, cmd("focus_start", {"minutes": 25}, sent_ms=NOW_MS + 2000), NOW_MS + 2000, Runner())
    assert meta(conn, "chill_until") == ""            # and a new session ends the chill
