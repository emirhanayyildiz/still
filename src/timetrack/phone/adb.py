"""Find the phone over (wireless) ADB and pull usage stats."""

from __future__ import annotations

import re
import shutil
import subprocess


class AdbError(RuntimeError):
    pass


def _adb(*args: str, timeout: float = 60) -> str:
    if not shutil.which("adb"):
        raise AdbError("adb not installed (sudo apt install adb)")
    try:
        r = subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise AdbError(f"adb {' '.join(args)} timed out") from e
    if r.returncode:
        raise AdbError((r.stderr or r.stdout).strip())
    return r.stdout


def devices() -> list[str]:
    out = _adb("devices")
    return [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip().endswith("\tdevice")]


def mdns_endpoints() -> list[str]:
    """ip:port of phones advertising wireless debugging (Android 11+)."""
    try:
        out = _adb("mdns", "services", timeout=10)
    except AdbError:
        return []
    return re.findall(r"_adb-tls-connect\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+:\d+)", out)


def connect(serial: str = "") -> str:
    """Return a usable device serial, connecting over Wi-Fi if needed."""
    if serial and ":" in serial and serial not in devices():
        _adb("connect", serial, timeout=15)
    live = devices()
    if serial:
        if serial in live:
            return serial
        raise AdbError(f"device {serial} not reachable; is wireless debugging on?")
    if live:
        return live[0]
    for ep in mdns_endpoints():
        out = _adb("connect", ep, timeout=15)
        if "connected" in out and ep in devices():
            return ep
    raise AdbError("no phone found. Enable Wireless debugging and run `adb connect IP:PORT` "
                   "(see README), or plug in USB.")


def shell(serial: str, *cmd: str, timeout: float = 120) -> str:
    return _adb("-s", serial, "shell", *cmd, timeout=timeout)


def dump_usagestats(serial: str) -> tuple[str, float]:
    """Stored daily files (~last 10 days of events) plus the live last-24h view.

    Returns (text, phone_now_epoch_seconds).
    """
    shell(serial, "dumpsys", "usagestats", "flush")
    history = shell(serial, "dumpsys", "usagestats", "file", "0", "daily", timeout=300)  # user 0 = main profile
    recent = shell(serial, "dumpsys", "usagestats", "-c")
    now_ms = shell(serial, "date", "+%s%3N").strip()
    now = int(now_ms) / 1000 if now_ms.isdigit() else float(shell(serial, "date", "+%s").strip())
    return history + "\n" + recent, now


def model(serial: str) -> str:
    return " ".join(shell(serial, "getprop", p).strip()
                    for p in ("ro.product.model", "ro.build.version.release"))


_INSTALL = re.compile(r"firstInstallTime=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")


def installed(serial: str, packages: list[str]) -> dict[str, str | None]:
    """For each package: its install time ("YYYY-MM-DD HH:MM:SS", phone-local) or None if absent."""
    present = {ln.removeprefix("package:").strip()
               for ln in shell(serial, "pm", "list", "packages", "--user", "0").splitlines()}
    out: dict[str, str | None] = {}
    for pkg in packages:
        if pkg not in present:
            out[pkg] = None
            continue
        m = _INSTALL.search(shell(serial, "dumpsys", "package", pkg))
        out[pkg] = m.group(1) if m else ""
    return out

