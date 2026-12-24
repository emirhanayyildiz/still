"""systemd --user service install/uninstall for the collector."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

UNIT_DIR = Path.home() / ".config/systemd/user"
UNIT = "timetrack.service"

UNIT_TEMPLATE = """\
[Unit]
Description=timetrack screen-time collector (niri)
PartOf=graphical-session.target
After=graphical-session.target
Requisite=graphical-session.target

[Service]
Type=simple
ExecStart={python} -m timetrack daemon
Restart=always
RestartSec=5
Nice=10
MemoryMax=300M

[Install]
WantedBy=graphical-session.target
"""


PHONE_UNIT = "timetrack-phone.service"
PHONE_TIMER = "timetrack-phone.timer"

PHONE_SERVICE_TEMPLATE = """\
[Unit]
Description=timetrack phone watcher: sync whenever the phone is reachable (USB or Wi-Fi)

[Service]
Type=simple
ExecStart={python} -m timetrack phone-watch
Restart=always
RestartSec=10
Nice=10

[Install]
WantedBy=default.target
"""


BT_UNIT = "timetrack-phone-bt.service"
BT_SERVICE_TEMPLATE = """\
[Unit]
Description=timetrack Bluetooth receiver for the phone app
After=bluetooth.service

[Service]
Type=simple
ExecStart={python} -m timetrack phone-bt
Restart=always
RestartSec=15
Nice=10

[Install]
WantedBy=default.target
"""

RELAY_UNIT = "timetrack-relay.service"
RELAY_SERVICE_TEMPLATE = """\
[Unit]
Description=timetrack phone sync through the encrypted relay
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
ExecStart={python} -m timetrack relay
Restart=on-failure
RestartSec=30
Nice=10

[Install]
WantedBy=default.target
"""

# The relay replaced these; their code stays for manual use (phone-sync, phone-watch, phone-bt).
OLD_PHONE_UNITS = (PHONE_UNIT, PHONE_TIMER, BT_UNIT)

REPORT_UNIT = "timetrack-report.service"
REPORT_TIMER = "timetrack-report.timer"

REPORT_SERVICE_TEMPLATE = """\
[Unit]
Description=timetrack weekly report

[Service]
Type=oneshot
ExecStart={python} -m timetrack report --notify
Nice=10
"""

REPORT_TIMER_TEMPLATE = """\
[Unit]
Description=Write the timetrack weekly report on Sunday evening

[Timer]
OnCalendar=Sun 21:00
Persistent=true

[Install]
WantedBy=timers.target
"""


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def install(phone_timer: bool = False, report_timer: bool = True) -> str:
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    (UNIT_DIR / UNIT).write_text(UNIT_TEMPLATE.format(python=sys.executable))
    units = [UNIT]
    if report_timer:
        (UNIT_DIR / REPORT_UNIT).write_text(REPORT_SERVICE_TEMPLATE.format(python=sys.executable))
        (UNIT_DIR / REPORT_TIMER).write_text(REPORT_TIMER_TEMPLATE)
        units.append(REPORT_TIMER)
    if phone_timer:                                  # the name predates the relay; the flag is --phone
        old = [name for name in OLD_PHONE_UNITS if (UNIT_DIR / name).exists()]
        if old:
            _systemctl("disable", "--now", *old)
            for name in old:
                (UNIT_DIR / name).unlink()
        (UNIT_DIR / RELAY_UNIT).write_text(RELAY_SERVICE_TEMPLATE.format(python=sys.executable))
        units.append(RELAY_UNIT)
    _systemctl("daemon-reload")
    r = _systemctl("enable", "--now", *units)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return status()


def uninstall() -> None:
    _systemctl("disable", "--now", UNIT, RELAY_UNIT, *OLD_PHONE_UNITS, REPORT_TIMER)
    for name in (UNIT, RELAY_UNIT, *OLD_PHONE_UNITS, REPORT_UNIT, REPORT_TIMER):
        (UNIT_DIR / name).unlink(missing_ok=True)
    _systemctl("daemon-reload")


def status() -> str:
    return _systemctl("is-active", UNIT).stdout.strip() or "not installed"
