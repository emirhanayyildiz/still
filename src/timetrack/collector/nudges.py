"""Live nudges: desktop notifications while you use the laptop.

Modelled on what users credit in other apps (RescueTime alerts, Rize break
reminders, StayFree limit warnings, Opal focus sessions), re-implemented from
their public behaviour:

* continuous short-form video (Shorts/Reels) past N minutes
* a daily "max" goal crossed (checked every few minutes from the DB)
* a break reminder after a long unbroken stretch at the screen
* during a focus session: an alert when a distracting app gets focus, repeated
  with a back-off (2, 5, then 10 more minutes; at most 4 per app per session) in
  rotating words so it doesn't fade into the background; a summary when the
  session ends, then a break notice sized to the session and a "back to work?"
  when the break is over
* downtime (iOS Screen Time): distracting apps late at night get a nudge,
  at most every 30 minutes

Pure state machine: times and the current session are passed in, and
notifications go to a `send(title, body, urgent=False)` callable. Focus-session
notifications are urgent, so they still show while the session's Do Not Disturb is on.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..insights.metrics import fmt_dur

Send = Callable[..., None]          # send(title, body, urgent=False)

# a distracting app is alerted on entry, then after this many more minutes of staying in it
ALERT_GAPS_MIN = (2, 5, 10)
ALERTS_PER_APP = 4
ALERT_LINES = (
    "{label}: {dis} distracted so far, {left} of focus left. Back to work?",
    "{left} left in this session, and {label} has had {dis} of it. Close it?",
    "Still in {label}? {dis} distracted this session; {left} to go.",
    "{left} of focus left, {dis} spent distracted. Close {label} and pick up where you left off.",
)
MIN_SESSION_FOR_BREAK = 5 * 60


def _minutes(seconds: float) -> str:
    return "under a minute" if seconds < 60 else fmt_dur(seconds)


def break_minutes(session_s: float) -> int:
    """Break after a session (research defaults): 5 min after <= 25, 8 after <= 50, else 10."""
    if session_s <= 25 * 60:
        return 5
    return 8 if session_s <= 50 * 60 else 10


@dataclass
class Current:
    label: str
    score: int
    afk: bool
    short_form: bool


@dataclass
class FocusState:
    until: float
    started: float
    productive: float = 0.0
    distracted: float = 0.0
    slips: int = 0
    alerts: dict = field(default_factory=dict)      # label -> alerts sent this session
    stay_label: str | None = None                   # the distracting app we are in right now
    stay_start: float = 0.0
    stay_alerts: int = 0                            # alerts sent during this stay
    lines_used: int = 0


class Nudger:
    def __init__(self, send: Send, *, short_form_minutes: float = 5, break_after_minutes: float = 90,
                 break_reset_minutes: float = 5, downtime: tuple[int, int] | None = (23, 6)):
        self.send = send
        self.sf_limit = short_form_minutes * 60
        self.break_after = break_after_minutes * 60
        self.break_reset = break_reset_minutes * 60
        self._sf_start: float | None = None
        self._sf_last = 0.0
        self._sf_sent = False
        self._active_start: float | None = None
        self._last_active = 0.0
        self._break_sent = False
        self._limits_sent: set[tuple[str, object]] = set()
        self.downtime = downtime
        self._downtime_sent = -1e12
        self._last_t: float | None = None
        self.focus: FocusState | None = None
        self.break_until: float | None = None
        self.dnd_held = lambda: False   # did we turn laptop Do Not Disturb on for this session?
        self.chill_until = 0.0          # chill mode: nothing speaks until then
        self._chilling = False

    # ---- per-tick ---------------------------------------------------------
    @property
    def chilling(self) -> bool:
        return self._chilling

    def set_chill(self, t: float, until: float) -> None:
        """Chill mode from the DB: while it lasts nothing is sent, and nothing seen in it is said afterwards."""
        self.chill_until = until
        self._chilling = t < until
        if self._chilling:
            self.focus = self.break_until = None            # no session summary, break or "back to work?" either
            self._sf_start = self._active_start = None      # streaks start from zero when it is over
            self._last_t = t

    def tick(self, t: float, cur: Current | None, hour: int | None = None) -> None:
        self._chilling = t < self.chill_until
        if self._chilling:
            self.set_chill(t, self.chill_until)
            return
        dt = 0.0 if self._last_t is None else min(t - self._last_t, 60.0)
        self._last_t = t
        active = cur is not None and not cur.afk
        self._short_form(t, cur, active)
        self._breaks(t, active)
        self._focus(t, cur, active, dt)
        self._break_over(t)
        if hour is not None:
            self._downtime(t, cur, active, hour)

    def in_downtime(self, hour: int) -> bool:
        if not self.downtime:
            return False
        start, end = self.downtime
        return (hour >= start or hour < end) if start > end else start <= hour < end

    def _downtime(self, t: float, cur: Current | None, active: bool, hour: int) -> None:
        if active and cur.score < 0 and self.in_downtime(hour) and t - self._downtime_sent >= 30 * 60:
            self._downtime_sent = t
            self.send("Downtime", f"It's past {self.downtime[0]}:00. {cur.label} will still be there tomorrow; "
                      "sleep is the best focus tool you have.")

    def _short_form(self, t: float, cur: Current | None, active: bool) -> None:
        if active and cur.short_form:
            if self._sf_start is None or t - self._sf_last > 60:
                self._sf_start, self._sf_sent = t, False
            self._sf_last = t
            if self.sf_limit and not self._sf_sent and t - self._sf_start >= self.sf_limit:
                self._sf_sent = True
                self.send("Short-form check", f"{fmt_dur(t - self._sf_start)} of {cur.label} in a row. "
                          "Is this what you meant to do? Close it and pick one long video instead.")

    def _breaks(self, t: float, active: bool) -> None:
        if active:
            if self._active_start is None or t - self._last_active > self.break_reset:
                self._active_start, self._break_sent = t, False
            self._last_active = t
            if self.break_after and not self._break_sent and t - self._active_start >= self.break_after:
                self._break_sent = True
                self.send("Take a break", f"{fmt_dur(t - self._active_start)} at the screen without a break. "
                          "Stand up, look far away, drink water — 5 minutes.")

    # ---- daily limits -----------------------------------------------------
    def check_limits(self, day: object, usage: list[tuple[str, float, float]]) -> None:
        """usage: (goal name, minutes so far today, max minutes)."""
        for name, value, target in usage:
            key = (name, day)
            if value > target and key not in self._limits_sent:
                self._limits_sent.add(key)
                if self._chilling:
                    continue        # passed while chilling: quiet for today
                self.send("Daily limit passed", f"{name}: {fmt_dur(value * 60)} today (limit {fmt_dur(target * 60)}).")

    # ---- focus sessions -----------------------------------------------------
    def set_focus(self, t: float, until: float | None, started: float | None = None) -> None:
        """The session from the DB: `until` (None/past = none running), `started` if known."""
        if self._chilling:
            return
        if until and until > t:
            if not self.focus or abs(self.focus.until - until) > 1:
                start = started if started is not None and started <= t else t
                self.focus = FocusState(until=until, started=start)
                self.break_until = None
        elif self.focus:
            self._end_focus(t)

    def _focus(self, t: float, cur: Current | None, active: bool, dt: float) -> None:
        f = self.focus
        if not f:
            return
        if t >= f.until:
            self._end_focus(t)
            return
        if not active or cur.score >= 0:
            f.stay_label = None
            if active and cur.score > 0:
                f.productive += dt
            return
        f.distracted += dt
        if f.stay_label != cur.label:              # switched into a distracting app: a slip
            f.stay_label, f.stay_start, f.stay_alerts = cur.label, t, 0
            f.slips += 1
        due = sum(ALERT_GAPS_MIN[:f.stay_alerts]) * 60
        if f.alerts.get(cur.label, 0) < ALERTS_PER_APP and f.stay_alerts <= len(ALERT_GAPS_MIN) \
                and t - f.stay_start >= due:
            f.stay_alerts += 1
            f.alerts[cur.label] = f.alerts.get(cur.label, 0) + 1
            line = ALERT_LINES[f.lines_used % len(ALERT_LINES)]
            f.lines_used += 1
            self.send("Focus session", line.format(label=cur.label, left=fmt_dur(f.until - t),
                                                   dis=_minutes(f.distracted)), urgent=True)

    def _end_focus(self, t: float) -> None:
        f, self.focus = self.focus, None
        total = max(0.0, min(t, f.until) - f.started)
        self.send("Focus session done", f"{fmt_dur(total)}: {fmt_dur(f.productive)} productive, "
                  f"{fmt_dur(f.distracted)} distracted, {f.slips} slip(s)."
                  + (f" Notifications were held for {fmt_dur(total)}." if self.dnd_held() else ""), urgent=True)
        if total < MIN_SESSION_FOR_BREAK:
            return
        mins = break_minutes(total)
        self.break_until = t + mins * 60
        self.send(f"Break: {mins} min", f"Step away for {mins} min: a short walk, a look out of a window, "
                  "or a stretch. Not the phone.", urgent=True)

    def _break_over(self, t: float) -> None:
        if self.break_until is not None and t >= self.break_until:
            self.break_until = None
            if not self.focus:
                self.send("Back to work?", "Break's over. Start the next focus session when you're ready.",
                          urgent=True)
