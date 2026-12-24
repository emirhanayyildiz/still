"""Site extraction from browser window titles, display labels, and redaction."""

from __future__ import annotations

import re
from typing import Any

from . import config as cfgmod

_BROWSER_SUFFIX = re.compile(
    r"\s+[—–-]\s+(?:Mozilla Firefox|Firefox|Google Chrome|Chromium|Brave|Zen Browser)"
    r"(?:\s+Private Browsing)?$"
)
# Written by the bundled Firefox helper extension: "[youtube.com/shorts] Title — Mozilla Firefox"
_EXT_PREFIX = re.compile(r"^\[(?P<host>[A-Za-z0-9.-]+\.[A-Za-z0-9]+|localhost)(?::\d+)?(?P<path>/[^\]]*)?\]\s*")
_URL = re.compile(r"https?://(?P<host>[^/\s:]+)(?::\d+)?(?P<path>/\S*)?")
_UNREAD = re.compile(r"^\(\d+\+?\)\s+")   # "(3) Video - YouTube" notification counters


def _normalize_host(host: str, path: str | None) -> str:
    host = host.lower().removeprefix("www.").removeprefix("m.")
    if host == "twitter.com":
        host = "x.com"
    if host.endswith("youtube.com") and path and path.startswith("/shorts"):
        return "youtube.com/shorts"
    return host


def clean_title(title: str) -> str:
    """Page title without the extension prefix, browser suffix, and unread counters."""
    title = _EXT_PREFIX.sub("", title)
    title = _BROWSER_SUFFIX.sub("", title)
    return _UNREAD.sub("", title).strip()


def is_browser(app_id: str, cfg: dict[str, Any] | None = None) -> bool:
    cfg = cfg or cfgmod.config()
    return app_id.lower() in {b.lower() for b in cfg.get("browsers", [])}


def extract_site(app_id: str, title: str, cfg: dict[str, Any] | None = None) -> str | None:
    cfg = cfg or cfgmod.config()
    if not is_browser(app_id, cfg):
        return None
    m = _EXT_PREFIX.match(title)
    if m:
        return _normalize_host(m["host"], m["path"])
    m = _URL.search(title)
    if m:
        return _normalize_host(m["host"], m["path"])
    page = clean_title(title)
    for rule in cfg.get("site_rules", []):   # re caches the compiled patterns
        if re.search(rule["title"], page):
            return rule["site"]
    return None


def label_for(device: str, app_id: str, title: str, site: str | None,
              cfg: dict[str, Any] | None = None) -> str:
    """Short human name for grouping: the site for browsers, else a friendly app name."""
    cfg = cfg or cfgmod.config()
    if device == "phone":
        names = cfg.get("phone", {}).get("names", {})
        return names.get(app_id) or app_id.rsplit(".", 1)[-1].capitalize()
    if site:
        return site
    if app_id in cfg.get("generic_app_ids", []) and title:
        return title.split(" - ")[-1][:40]
    return cfg.get("app_names", {}).get(app_id) or app_id


_EDITOR_SUFFIX = re.compile(r" - (?:Visual Studio Code|VSCodium|Cursor|Zed)(?: - Insiders)?$")
_TERM_PATH = re.compile(r"^(?:[\w.-]+@[\w.-]+:\s*)?~/(?:Projects|projects|code|src|dev|work)/(?P<project>[\w.-]+)")
_EDITOR_APPS = re.compile(r"VSCode|^code$|codium|cursor|zed", re.IGNORECASE)
_TERM_APPS = re.compile(r"kitty|alacritty|foot|ghostty|wezterm|terminal|console|konsole", re.IGNORECASE)


def project_for(app_id: str, title: str) -> str | None:
    """Project name from editor/terminal window titles (WakaTime-style, no plugin needed).

    VS Code: "main.py - lapse - Visual Studio Code" -> "lapse".
    Terminals: "~/Projects/lapse: python train.py" -> "lapse".
    """
    if _EDITOR_APPS.search(app_id):
        t = title.strip().removeprefix("● ")
        if _EDITOR_SUFFIX.search(t):
            project = _EDITOR_SUFFIX.sub("", t).split(" - ")[-1].strip()
            if project and project not in ("Welcome", "Untitled", "Settings"):
                return project
    if _TERM_APPS.search(app_id):
        m = _TERM_PATH.match(title.strip())
        if m:
            return m["project"]
    return None


_SHORT_TITLE = re.compile(r"#shorts\b|\breels?\b", re.IGNORECASE)
_SHORT_DETAIL = re.compile(r"reel|short|clips", re.IGNORECASE)


def is_short_form(site: str | None, title: str = "", detail: str | None = None) -> bool:
    """YouTube Shorts / Instagram Reels / TikTok-style feeds, on either device."""
    if site and (site.endswith("/shorts") or site.endswith("/reels") or site.endswith("/reel")
                 or "tiktok" in site):
        return True
    if detail and _SHORT_DETAIL.search(detail):
        return True
    return bool(site and _SHORT_TITLE.search(title))


def should_redact(app_id: str, title: str, cfg: dict[str, Any] | None = None) -> bool:
    cfg = cfg or cfgmod.config()
    for rule in cfg.get("redact", []):
        if all(re.search(rx, {"app": app_id, "title": title}[k]) for k, rx in rule.items()):
            return True
    return False
