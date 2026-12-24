import pytest

from timetrack.collector.nudges import Current, Nudger, break_minutes

SHORTS = Current("youtube.com/shorts", -2, False, True)
CODE = Current("VS Code", 2, False, False)
REDDIT = Current("reddit.com", -2, False, False)
AFK = Current("VS Code", 2, True, False)


YOUTUBE = Current("youtube.com", -2, False, False)


def make(**kw):
    sent = []
    return Nudger(lambda title, body, urgent=False: sent.append((title, body)), **kw), sent


def make_urgent(**kw):
    sent = []
    return Nudger(lambda title, body, urgent=False: sent.append((title, urgent)), **kw), sent


def play(n, script, t=0, step=5):
    """Tick through [(current, seconds)]; returns the time reached."""
    for cur, secs in script:
        for _ in range(0, secs, step):
            n.tick(t, cur)
            t += step
    return t


def test_short_form_nudges_once_after_threshold():
    n, sent = make(short_form_minutes=5)
    for t in range(0, 301, 5):
        n.tick(t, SHORTS)
    assert [s[0] for s in sent] == ["Short-form check"]
    for t in range(305, 900, 5):
        n.tick(t, SHORTS)
    assert len(sent) == 1


def test_short_form_streak_resets_after_a_minute_away():
    n, sent = make(short_form_minutes=5)
    for t in range(0, 200, 5):
        n.tick(t, SHORTS)
    for t in range(200, 300, 5):
        n.tick(t, CODE)
    for t in range(300, 480, 5):
        n.tick(t, SHORTS)
    assert sent == []                      # 3 min + 3 min, never 5 in a row


def test_break_reminder_and_reset_by_afk():
    n, sent = make(break_after_minutes=90, break_reset_minutes=5)
    for t in range(0, 85 * 60, 30):
        n.tick(t, CODE)
    for t in range(85 * 60, 91 * 60, 30):
        n.tick(t, AFK)                      # 6 min away resets the stretch
    for t in range(91 * 60, 170 * 60, 30):
        n.tick(t, CODE)
    assert sent == []
    for t in range(170 * 60, 182 * 60, 30):
        n.tick(t, CODE)
    assert [s[0] for s in sent] == ["Take a break"]


def test_daily_limit_notifies_once_per_goal_per_day():
    n, sent = make()
    n.check_limits("d1", [("Instagram < 30 min/day", 20, 30)])
    n.check_limits("d1", [("Instagram < 30 min/day", 31, 30)])
    n.check_limits("d1", [("Instagram < 30 min/day", 45, 30)])
    n.check_limits("d2", [("Instagram < 30 min/day", 31, 30)])
    assert len(sent) == 2


def test_focus_session_alerts_on_every_entry_and_summarises_with_slips():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 1500)
    play(n, [(CODE, 600), (REDDIT, 60), (CODE, 300), (REDDIT, 30), (CODE, 505)])
    n.tick(1500, CODE)
    titles = [s[0] for s in sent]
    assert titles == ["Focus session", "Focus session", "Focus session done", "Break: 5 min"]
    assert "2 slip(s)" in sent[2][1] and "1m 30s" not in sent[2][1]


def test_distracting_alert_backs_off_2_5_10_minutes_and_rotates_its_words():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 3 * 3600)
    play(n, [(REDDIT, 40 * 60)])
    alerts = [(i, b) for i, (title, b) in enumerate(sent) if title == "Focus session"]
    assert len(alerts) == 4                                          # entry, +2, +5, +10 min, then quiet
    times = []
    n2, sent2 = make(break_after_minutes=0, short_form_minutes=0)
    n2.set_focus(0, 3 * 3600)
    t = 0
    while t < 40 * 60:
        before = len(sent2)
        n2.tick(t, REDDIT)
        if len(sent2) > before:
            times.append(t)
        t += 5
    assert times == [0, 120, 420, 1020]
    bodies = [b for _, b in alerts]
    assert len(set(bodies)) == 4                                    # never the same words twice in a row
    assert all("reddit.com" in b and "left" in b or "to go" in b for b in bodies)
    assert "3h 00m" in bodies[0] and "under a minute" in bodies[0] and "17m" in bodies[3]                 # minutes left and time distracted


def test_alerts_are_capped_per_app_but_a_new_app_alerts_at_once():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 3 * 3600)
    script = [(REDDIT, 30), (CODE, 30)] * 6 + [(YOUTUBE, 30)]
    play(n, script)
    bodies = [b for title, b in sent if title == "Focus session"]
    assert sum("reddit.com" in b for b in bodies) == 4             # 6 entries, at most 4 alerts
    assert "youtube.com" in bodies[-1]
    assert n.focus.slips == 7


def test_switching_between_distracting_apps_is_a_new_slip_but_staying_is_not():
    n, _ = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 3600)
    play(n, [(REDDIT, 300), (YOUTUBE, 300), (AFK, 60), (YOUTUBE, 60)])
    assert n.focus.slips == 3


def test_focus_notifications_are_urgent_and_others_are_not():
    n, sent = make_urgent(break_after_minutes=0, short_form_minutes=5)
    n.set_focus(0, 1800)
    play(n, [(REDDIT, 30), (SHORTS, 400)])
    n.tick(1800, CODE)
    n.tick(1800 + 8 * 60, CODE)
    urgent = dict(sent)
    assert urgent["Short-form check"] is False
    for title in ("Focus session", "Focus session done", "Break: 8 min", "Back to work?"):
        assert urgent[title] is True


@pytest.mark.parametrize("minutes, brk", [(10, 5), (25, 5), (26, 8), (50, 8), (51, 10), (90, 10)])
def test_break_length_scales_with_the_session(minutes, brk):
    assert break_minutes(minutes * 60) == brk


def test_break_notice_then_back_to_work_when_it_ends():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 50 * 60)
    play(n, [(CODE, 50 * 60 + 5)])
    assert [s[0] for s in sent] == ["Focus session done", "Break: 8 min"]
    assert "walk" in sent[1][1] and "window" in sent[1][1] and "stretch" in sent[1][1]
    assert "Not the phone" in sent[1][1]
    play(n, [(AFK, 8 * 60)], t=50 * 60 + 5)
    assert [s[0] for s in sent][-1] == "Back to work?"
    play(n, [(CODE, 600)], t=60 * 60)
    assert [s[0] for s in sent].count("Back to work?") == 1


def test_a_new_session_during_the_break_cancels_back_to_work():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 25 * 60)
    play(n, [(CODE, 25 * 60 + 5)])
    n.set_focus(26 * 60, 26 * 60 + 3000)
    play(n, [(CODE, 600)], t=26 * 60)
    assert "Back to work?" not in [s[0] for s in sent]


def test_stopping_early_uses_the_actual_length_and_skips_tiny_sessions():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(0, 90 * 60)
    play(n, [(CODE, 20 * 60)])
    n.set_focus(20 * 60, None)                                       # stopped after 20 min
    assert [s[0] for s in sent] == ["Focus session done", "Break: 5 min"]
    assert sent[0][1].startswith("20m:")
    n2, sent2 = make(break_after_minutes=0, short_form_minutes=0)
    n2.set_focus(0, 50 * 60)
    play(n2, [(CODE, 120)])
    n2.set_focus(120, None)
    assert [s[0] for s in sent2] == ["Focus session done"]


def test_session_start_comes_from_the_db_after_a_restart():
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.set_focus(1800, 3000, started=0)                               # collector restarted 30 min in
    assert n.focus.started == 0
    play(n, [(CODE, 1205)], t=1800)
    assert sent[0][1].startswith("50m:") and sent[1][0] == "Break: 8 min"
    n.set_focus(5000, 9000, started=9999)                            # a start in the future is not trusted
    assert n.focus.started == 5000


def test_downtime_nudges_distractions_at_night_every_30_min():
    n, sent = make(break_after_minutes=0, short_form_minutes=0, downtime=(23, 6))
    for t in range(0, 3600, 30):
        n.tick(t, REDDIT, hour=12)          # daytime: nothing
    for t in range(3600, 3600 + 45 * 60, 30):
        n.tick(t, REDDIT, hour=23)
    for t in range(9000, 9600, 30):
        n.tick(t, CODE, hour=0)             # working late is not nagged
    assert [s[0] for s in sent] == ["Downtime", "Downtime"]
    assert n.in_downtime(2) and not n.in_downtime(6) and not n.in_downtime(22)


@pytest.mark.parametrize("dnd", [False, True])
def test_summary_says_how_long_notifications_were_held_when_dnd_is_on(dnd):
    n, sent = make(break_after_minutes=0, short_form_minutes=0)
    n.dnd_held = lambda: dnd
    n.set_focus(0, 25 * 60)
    play(n, [(CODE, 25 * 60 + 5)])
    assert ("Notifications were held for 25m." in sent[0][1]) is dnd


def test_chill_silences_every_nudge_and_what_it_saw_does_not_come_back():
    n, sent = make(short_form_minutes=5)
    n.set_chill(0, 10_000)
    for t in range(0, 901, 5):
        n.tick(t, SHORTS, 2)                          # past the short-form limit, and in downtime
    n.check_limits("d", [("distracting", 200, 60)])
    assert sent == []
    for t in range(10_000, 10_100, 5):                # chill over: the clock starts from zero
        n.tick(t, SHORTS)
    assert sent == []
    n.check_limits("d", [("distracting", 220, 60)])   # the limit passed while chilling stays quiet today
    assert sent == []
    n.check_limits("d2", [("distracting", 80, 60)])   # tomorrow it speaks again
    assert [s[0] for s in sent] == ["Daily limit passed"]
