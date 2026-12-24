"""niri IPC event-stream parsing.

Schema verified against `niri msg --json event-stream` on niri 26.04. Each line
is a single-key object, e.g. {"WindowFocusChanged": {"id": 17}}. On connect
niri sends full snapshots (WorkspacesChanged, WindowsChanged), then deltas:
WindowOpenedOrChanged {window}, WindowClosed {id}, WindowFocusChanged {id|null}.
Focus becomes null while the overview is open or on an empty workspace.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Focus:
    app_id: str
    title: str


class NiriState:
    def __init__(self) -> None:
        self.windows: dict[int, dict[str, Any]] = {}
        self.focused_id: int | None = None

    def apply(self, event: dict[str, Any]) -> None:
        (kind, body), = event.items()
        if kind == "WindowsChanged":
            self.windows = {w["id"]: w for w in body["windows"]}
            self.focused_id = next((w["id"] for w in body["windows"] if w.get("is_focused")), None)
        elif kind == "WindowOpenedOrChanged":
            w = body["window"]
            self.windows[w["id"]] = w
            if w.get("is_focused"):
                self.focused_id = w["id"]
        elif kind == "WindowClosed":
            self.windows.pop(body["id"], None)
            if self.focused_id == body["id"]:
                self.focused_id = None
        elif kind == "WindowFocusChanged":
            self.focused_id = body["id"]

    @property
    def focus(self) -> Focus | None:
        w = self.windows.get(self.focused_id) if self.focused_id is not None else None
        if w is None:
            return None
        return Focus(w.get("app_id") or "unknown", w.get("title") or "")


def socket_path() -> str | None:
    """$NIRI_SOCKET if it still exists, else the newest niri socket for this user.

    The socket name embeds niri's PID, so after a compositor restart the
    inherited environment variable points at a dead path.
    """
    env = os.environ.get("NIRI_SOCKET")
    if env and os.path.exists(env):
        return env
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    candidates = glob.glob(os.path.join(runtime, "niri.*.sock"))
    return max(candidates, key=os.path.getmtime) if candidates else None
