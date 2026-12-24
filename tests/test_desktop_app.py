"""`timetrack app` (a chrome --app window) and `timetrack install-app` (launcher + icon)."""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from timetrack import desktop
from timetrack.cli import app


def test_desktop_entry_is_named_still_and_runs_the_app_command():
    text = desktop.desktop_entry("/opt/py/bin/python", Path("/home/u/.local/share/icons/timetrack.png"))
    lines = text.splitlines()
    assert lines[0] == "[Desktop Entry]"
    for want in ("Type=Application", "Name=still", "Exec=/opt/py/bin/python -m timetrack app",
                 "Icon=/home/u/.local/share/icons/timetrack.png", "Terminal=false", "StartupWMClass=timetrack"):
        assert want in lines
    assert text.endswith("\n")


def test_install_writes_the_launcher_and_copies_the_icon(tmp_path):
    apps, icons = tmp_path / "applications", tmp_path / "icons"
    entry = desktop.install(apps, icons, python="/opt/py/bin/python")
    assert entry == apps / "timetrack.desktop"       # same name as install-launcher: replaces it, no second entry
    icon = icons / "hicolor/256x256/apps/timetrack.png"
    assert icon.read_bytes() == desktop.ICON.read_bytes()
    assert icon.read_bytes().startswith(b"\x89PNG")
    text = entry.read_text()
    assert f"Icon={icon}" in text and "Name=still" in text


def test_install_twice_overwrites(tmp_path):
    desktop.install(tmp_path / "a", tmp_path / "i", python="/one/python")
    entry = desktop.install(tmp_path / "a", tmp_path / "i", python="/two/python")
    assert "/two/python" in entry.read_text() and "/one/python" not in entry.read_text()


def test_chrome_command_is_an_app_window_with_its_own_class_and_profile(tmp_path):
    cmd = desktop.chrome_command("/usr/bin/google-chrome", "http://127.0.0.1:8501", tmp_path / "profile")
    assert cmd[0] == "/usr/bin/google-chrome"
    assert "--app=http://127.0.0.1:8501" in cmd
    assert "--class=timetrack" in cmd
    assert f"--user-data-dir={tmp_path / 'profile'}" in cmd


def test_find_chrome_prefers_google_chrome(monkeypatch):
    found = {"google-chrome": "/usr/bin/google-chrome", "chromium": "/usr/bin/chromium"}
    monkeypatch.setattr(desktop.shutil, "which", lambda name: found.get(name))
    assert desktop.find_chrome() == "/usr/bin/google-chrome"
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    assert desktop.find_chrome() is None


@pytest.fixture
def popen(monkeypatch):
    calls = []

    class P:
        def __init__(self, argv, **kw):
            calls.append((argv, kw))

    monkeypatch.setattr(subprocess, "Popen", P)
    monkeypatch.setattr(desktop, "find_chrome", lambda: "/usr/bin/google-chrome")
    monkeypatch.setattr(desktop, "PROFILE", Path("/tmp/profile-x"))
    return calls


def test_app_with_a_running_dashboard_just_opens_the_window(popen, monkeypatch):
    monkeypatch.setattr(desktop, "is_up", lambda port: True)
    out = CliRunner().invoke(app, ["app", "--port", "8123"])
    assert out.exit_code == 0, out.output
    assert [c[0][0] for c in popen] == ["/usr/bin/google-chrome"]
    assert "--app=http://127.0.0.1:8123" in popen[0][0]


def test_app_starts_the_dashboard_first_when_it_is_down(popen, monkeypatch):
    state = {"up": False}
    monkeypatch.setattr(desktop, "is_up", lambda port: state["up"])

    def wait(port, timeout=30):
        state["up"] = True
        return True

    monkeypatch.setattr(desktop, "wait_up", wait)
    out = CliRunner().invoke(app, ["--demo", "app"])
    assert out.exit_code == 0, out.output
    dash, chrome = popen
    assert dash[0][1:5] == ["-m", "timetrack", "--demo", "dashboard"] and "--port" in dash[0]
    assert dash[1]["start_new_session"] is True          # outlives the app window
    assert chrome[0][0] == "/usr/bin/google-chrome"


def test_app_without_chrome_says_so(monkeypatch):
    monkeypatch.setattr(desktop, "find_chrome", lambda: None)
    monkeypatch.setattr(desktop, "is_up", lambda port: True)
    out = CliRunner().invoke(app, ["app"])
    assert out.exit_code == 1 and "chrome" in out.output.lower()


def test_install_app_command_writes_into_the_given_dirs(tmp_path):
    out = CliRunner().invoke(app, ["install-app", "--apps-dir", str(tmp_path / "a"), "--icons-dir", str(tmp_path / "i")])
    assert out.exit_code == 0, out.output
    assert (tmp_path / "a/timetrack.desktop").exists()
    assert (tmp_path / "i/hicolor/256x256/apps/timetrack.png").exists()
