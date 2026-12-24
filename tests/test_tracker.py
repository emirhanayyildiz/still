from timetrack.collector.niri import Focus
from timetrack.collector.tracker import LOCKSCREEN, Tracker


class MemSink:
    def __init__(self):
        self.rows = {}

    def insert(self, s):
        rid = len(self.rows) + 1
        s.id = rid
        self.rows[rid] = s
        return rid

    def update_end(self, rid, end, open_):
        self.rows[rid].end_ts = end
        self.rows[rid].open = open_

    def spans(self):
        return [(s.start_ts, s.end_ts, s.app_id, s.title, s.afk) for s in self.rows.values()]


CODE = Focus("code", "main.py")
FF = Focus("firefox", "YouTube — Mozilla Firefox")


def make():
    sink = MemSink()
    return Tracker(sink, min_session=1.0, flush_interval=30), sink


def test_focus_switches_create_sessions():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_focus(100, FF)
    t.close(160)
    assert sink.spans() == [(0, 100, "code", "main.py", False),
                            (100, 160, "firefox", FF.title, False)]


def test_title_change_splits_session():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_focus(50, Focus("code", "other.py"))
    t.close(60)
    assert [s[3] for s in sink.spans()] == ["main.py", "other.py"]


def test_flicker_shorter_than_min_session_is_absorbed():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_focus(10, Focus("firefox", "Mozilla Firefox"))     # loading title
    t.set_focus(10.4, FF)                                     # real title 0.4 s later
    t.close(70)
    assert sink.spans() == [(0, 10, "code", "main.py", False),
                            (10, 70, "firefox", FF.title, False)]


def test_idle_is_backdated_and_resume_reopens():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_idle(600 - 180, True)       # swayidle fired at 600 after a 180 s timeout
    t.set_idle(900, False)
    t.close(1000)
    assert sink.spans() == [(0, 420, "code", "main.py", False),
                            (420, 900, "code", "main.py", True),
                            (900, 1000, "code", "main.py", False)]


def test_idle_backdate_never_precedes_current_session_start():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_focus(500, FF)
    t.set_idle(420, True)             # backdate lands before the Firefox session began
    t.close(800)
    assert sink.spans() == [(0, 500, "code", "main.py", False),
                            (500, 800, "firefox", FF.title, True)]


def test_lock_overrides_idle_and_unlock_restores_focus():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_locked(100, True)
    t.set_idle(200, True)             # idle fires while locked: still one lock session
    t.set_locked(400, False)
    t.close(500)
    assert sink.spans() == [(0, 100, "code", "main.py", False),
                            (100, 400, LOCKSCREEN, "", True),
                            (400, 500, "code", "main.py", False)]


def test_suspend_time_is_not_recorded():
    t, sink = make()
    t.set_focus(0, CODE)
    t.suspend(100)
    t.wake(5000)
    t.close(5100)
    assert sink.spans() == [(0, 100, "code", "main.py", False),
                            (5000, 5100, "code", "main.py", False)]


def test_flush_writes_open_session_then_close_finalises_same_row():
    t, sink = make()
    t.set_focus(0, CODE)
    assert t.tick(30)
    assert len(sink.rows) == 1 and sink.rows[1].open and sink.rows[1].end_ts == 30
    assert not t.tick(40)
    t.set_focus(50, FF)
    assert sink.rows[1].end_ts == 50 and not sink.rows[1].open
    assert len(sink.rows) == 1        # new session is written lazily
    t.close(60)
    assert len(sink.rows) == 2


def test_no_focus_records_nothing():
    t, sink = make()
    t.set_focus(0, CODE)
    t.set_focus(10, None)             # overview open / empty workspace
    t.set_focus(20, FF)
    t.close(30)
    assert [(s[0], s[1]) for s in sink.spans()] == [(0, 10), (20, 30)]
