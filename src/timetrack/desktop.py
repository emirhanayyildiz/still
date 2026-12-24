"""Open the dashboard like a desktop app (a chrome --app window) and install its launcher."""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

NAME = "still"
WM_CLASS = "timetrack"
ICON = Path(__file__).parent / "dashboard" / "static" / "still.png"
APPS_DIR = Path.home() / ".local/share/applications"
ICONS_DIR = Path.home() / ".local/share/icons"
PROFILE = Path.home() / ".local/share/timetrack/app-profile"     # its own chrome process, so --class sticks
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


def desktop_entry(python: str, icon: Path) -> str:
    return (f"[Desktop Entry]\nType=Application\nName={NAME}\nGenericName=Screen time\n"
            "Comment=Where your time goes: laptop + phone\n"
            f"Exec={python} -m timetrack app\nIcon={icon}\nTerminal=false\n"
            f"StartupWMClass={WM_CLASS}\nCategories=Utility;\n")


def install(apps_dir: Path = APPS_DIR, icons_dir: Path = ICONS_DIR, python: str | None = None) -> Path:
    """Write the launcher (same file name as `install-launcher`, so it replaces that one) and the icon."""
    icon = icons_dir / "hicolor/256x256/apps/timetrack.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICON, icon)
    apps_dir.mkdir(parents=True, exist_ok=True)
    entry = apps_dir / "timetrack.desktop"
    entry.write_text(desktop_entry(python or sys.executable, icon))
    return entry


def find_chrome() -> str | None:
    return next((p for p in map(shutil.which, BROWSERS) if p), None)


def chrome_command(chrome: str, url: str, profile: Path = PROFILE) -> list[str]:
    return [chrome, f"--app={url}", f"--class={WM_CLASS}", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check"]


def is_up(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_up(port: int, timeout: float = 30) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if is_up(port):
            return True
        time.sleep(0.3)
    return False


def open_app(port: int, demo: bool = False) -> str:
    """Start the dashboard if it is not up, then open the window. Returns the url; raises RuntimeError."""
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("no google-chrome or chromium found on PATH")
    if not is_up(port):
        cmd = [sys.executable, "-m", "timetrack", *(["--demo"] if demo else []), "dashboard", "--port", str(port)]
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_up(port):
            raise RuntimeError(f"the dashboard did not come up on port {port}")
    url = f"http://127.0.0.1:{port}"
    PROFILE.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(chrome_command(chrome, url), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return url
