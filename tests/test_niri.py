import json
from pathlib import Path

from timetrack.collector.daemon import player_matches
from timetrack.collector.niri import Focus, NiriState

FIXTURE = Path(__file__).parent / "fixtures" / "niri_events.jsonl"


def events():
    return [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]


def test_snapshot_sets_focus_from_is_focused():
    st = NiriState()
    snap = next(e for e in events() if "WindowsChanged" in e)
    st.apply(snap)
    focused = [w for w in snap["WindowsChanged"]["windows"] if w["is_focused"]]
    assert st.focus == Focus(focused[0]["app_id"], focused[0]["title"])


def test_replay_recorded_stream_tracks_every_focus_change():
    st = NiriState()
    seen = []
    for e in events():
        st.apply(e)
        if "WindowFocusChanged" in e:
            seen.append(st.focus)
            wid = e["WindowFocusChanged"]["id"]
            if wid is None:
                assert st.focus is None
            else:
                assert st.focus is not None
                assert st.focus.app_id == st.windows[wid]["app_id"]
    assert len(seen) > 5
    assert any(f and f.app_id == "firefox" for f in seen)


def test_title_change_of_focused_window_updates_focus():
    st = NiriState()
    win = {"id": 5, "title": "Mozilla Firefox", "app_id": "firefox", "is_focused": True}
    st.apply({"WindowsChanged": {"windows": [win]}})
    st.apply({"WindowOpenedOrChanged": {"window": {**win, "title": "GitHub — Mozilla Firefox"}}})
    assert st.focus == Focus("firefox", "GitHub — Mozilla Firefox")


def test_closing_focused_window_clears_focus():
    st = NiriState()
    st.apply({"WindowsChanged": {"windows": [{"id": 1, "app_id": "kitty", "title": "~", "is_focused": True}]}})
    st.apply({"WindowClosed": {"id": 1}})
    assert st.focus is None


def test_unknown_events_are_ignored():
    st = NiriState()
    st.apply({"SomeFutureEvent": {"x": 1}})
    assert st.focus is None


def test_player_matches_focused_app():
    assert player_matches("firefox.instance_1_74", "firefox")
    assert player_matches("chromium.instance123", "chromium")
    assert player_matches("mpv", "io.mpv.Mpv")
    assert not player_matches("spotify", "firefox")
