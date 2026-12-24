"""`timetrack demo`: 30 days of realistic fake laptop + phone data in a separate DB.

The persona: a student/developer who codes in the morning, drifts in the
afternoon, and loses late evenings to Instagram reels and YouTube on 4-5
nights a week, slowly improving over the month (so trends show something).
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config as cfgmod
from . import db
from .categories import Categorizer
from .insights.data import local_tz
from .sites import extract_site

FF = " — Mozilla Firefox"

WORK = [  # (app_id, title, weight, mean minutes)
    ("com.microsoft.VSCode", "model.py - ocr-project - Visual Studio Code", 6, 9),
    ("com.microsoft.VSCode", "train.py - ocr-project - Visual Studio Code", 4, 8),
    ("com.microsoft.VSCode", "dataset.py - ocr-project - Visual Studio Code", 3, 6),
    ("com.microsoft.VSCode", "cli.py - lapse - Visual Studio Code", 3, 7),
    ("kitty", "~/Projects/ocr-project: python train.py", 4, 4),
    ("kitty", "nvim notes.md", 1, 5),
    ("electron", "Claude", 3, 4),
    ("firefox", "you/ocr-project: OCR experiments · GitHub" + FF, 2, 3),
    ("firefox", "python - How to batch images in PyTorch - Stack Overflow" + FF, 2, 2),
    ("firefox", "torch.utils.data — PyTorch documentation" + FF, 2, 4),
    ("firefox", "Two Sum - LeetCode" + FF, 1, 12),
    ("firefox", "[huggingface.co/datasets] someone/handwriting-dataset · Datasets" + FF, 1, 3),
]
BLIPS = [  # quick interruptions while working
    ("firefox", "(3) WhatsApp" + FF, 5, 1.2),
    ("firefox", "Inbox (12) - me@example.com - Gmail" + FF, 2, 1.5),
    ("firefox", "r/MachineLearning" + FF, 1, 4),
    ("org.telegram.desktop", "Telegram", 1, 1),
]
LEISURE = [
    ("firefox", "(4) Funny fails compilation 2026 - YouTube" + FF, 4, 14),
    ("firefox", "[youtube.com/shorts] wait for it 😂 #shorts" + FF, 4, 9),
    ("firefox", "[youtube.com/watch] Valorant ranked highlights - YouTube" + FF, 3, 18),
    ("firefox", "r/india" + FF, 3, 7),
    ("firefox", "Instagram" + FF, 2, 8),
    ("firefox", "Home / X" + FF, 2, 6),
    ("firefox", "Netflix" + FF, 1, 40),
    ("firefox", "NPTEL Deep Learning Lecture 12 - YouTube" + FF, 2, 35),
    ("firefox", "Python tutorial: decorators explained - YouTube" + FF, 1, 15),
    ("spotify", "Spotify Premium", 1, 5),
]
PHONE_FIRST = [  # (package, weight, mean minutes, detail)
    ("com.whatsapp", 32, 1.5, "HomeActivity"),
    ("com.instagram.android", 26, 6, "InstagramMainActivity"),
    ("com.google.android.youtube", 9, 8, "WatchWhileActivity"),
    ("com.android.chrome", 8, 3, "ChromeTabbedActivity"),
    ("com.google.android.gm", 5, 1.5, "ConversationListActivity"),
    ("com.reddit.frontpage", 5, 6, "MainActivity"),
    ("com.phonepe.app", 3, 1, "Navigator_MainActivity"),
    ("com.sec.android.app.camera", 3, 1, "Camera"),
    ("com.anthropic.claude", 3, 3, "MainActivity"),
    ("com.google.android.apps.maps", 2, 2, "MapsActivity"),
    ("in.swiggy.android", 2, 3, "HomeActivity"),
    ("com.duolingo", 2, 5, "HomeActivity"),
]


def _pick(rng: random.Random, items):
    return rng.choices(items, weights=[i[2] if len(i) == 4 and isinstance(i[2], int) else i[1] for i in items])[0]


def _dur(rng: random.Random, mean_min: float) -> float:
    return max(15.0, rng.lognormvariate(0, 0.6) * mean_min * 60 * 0.85)


class _Gen:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.sessions: list[db.Session] = []
        self.events: list[tuple] = []

    def laptop(self, t: float, app_id: str, title: str, dur: float, afk: bool = False) -> float:
        self.sessions.append(db.Session(t, t + dur, "laptop", app_id, title, afk=afk, source="demo",
                                        detail="idle" if afk else None))
        return t + dur

    def block(self, t: float, end: float, mode: str, distract: float) -> None:
        """Fill [t, end) with laptop activity. mode: work | leisure."""
        rng = self.rng
        while t < end - 30:
            r = rng.random()
            if mode == "work" and r < distract:
                app_id, title, _, mean = _pick(rng, LEISURE[:6])
            elif mode == "work" and r < distract + 0.22:
                app_id, title, _, mean = _pick(rng, BLIPS)
            elif mode == "work":
                app_id, title, _, mean = _pick(rng, WORK)
            else:
                app_id, title, _, mean = _pick(rng, LEISURE if r > 0.12 else WORK)
            t = self.laptop(t, app_id, title, min(_dur(rng, mean), end - t))
            if rng.random() < 0.04:   # stepped away
                t = self.laptop(t, app_id, title, rng.uniform(4, 25) * 60, afk=True)

    def phone(self, t: float, n_apps: int, late: bool = False) -> float:
        rng = self.rng
        self.events.append((t, "screen_on", "", "demo"))
        self.events.append((t + 1.5, "unlock", "", "demo"))
        t += rng.uniform(2, 6)
        for i in range(n_apps):
            if late and i == 0:
                pkg, mean, detail = "com.instagram.android", rng.uniform(25, 60), "ReelViewerActivity"
            else:
                pkg, _, mean, detail = rng.choices(PHONE_FIRST, weights=[p[1] for p in PHONE_FIRST])[0]
            d = _dur(rng, mean)
            self.sessions.append(db.Session(t, t + d, "phone", pkg, detail=detail, source="demo",
                                            dedupe_key=f"phone:{pkg}:{int(t * 1000)}"))
            t += d + rng.uniform(1, 4)
        self.events.append((t, "screen_off", "", "demo"))
        return t

    def notifications(self, t0: float, t1: float, n: int) -> None:
        for _ in range(n):
            pkg = self.rng.choice(["com.whatsapp", "com.whatsapp", "com.instagram.android", "com.google.android.gm"])
            self.events.append((self.rng.uniform(t0, t1), "notification", pkg, "demo"))


def generate(days: int = 30, seed: int = 7, end: date | None = None) -> _Gen:
    tz = local_tz()
    end = end or (datetime.now(tz) - timedelta(hours=4)).date()
    g = _Gen(seed)
    rng = g.rng
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        progress = i / max(1, days - 1)                 # 0 → 1 across the month: slowly improving
        weekend = d.weekday() >= 5
        base = datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()
        h = lambda x: base + x * 3600  # noqa: E731
        distract = (0.16 if weekend else 0.10) * (1.15 - 0.4 * progress)

        if not weekend:
            g.block(h(9 + rng.uniform(0, 1)), h(12.9 + rng.uniform(0, 0.4)), "work", distract)
            g.block(h(14 + rng.uniform(0, 0.7)), h(17.5 + rng.uniform(0, 1)), "work", distract * 2.2)
        else:
            g.block(h(11 + rng.uniform(0, 1.5)), h(13.5), "work", distract * 1.5)
        if rng.random() < 0.6:
            g.block(h(19 + rng.uniform(0, 0.5)), h(20 + rng.uniform(0, 0.3)), "leisure", 0)
        g.block(h(21 + rng.uniform(0, 0.5)), h(22.3 + rng.uniform(0, 0.8)),
                "work" if rng.random() < 0.3 + 0.3 * progress else "leisure", distract)

        # phone: pickups throughout the waking day, denser in the evening
        t = h(7.5 + rng.uniform(0, 1))
        while t < h(23):
            hour = (t - base) / 3600
            rate = 2.0 if hour < 12 else 2.6 if hour < 18 else 4.2        # pickups per hour
            rate *= 1.1 - 0.25 * progress
            t += rng.expovariate(rate) * 3600
            if t >= h(23):
                break
            t = g.phone(t, rng.choice([1, 1, 1, 2, 2, 3]))
        # late-night doomscroll on most nights, less often as the month goes on
        if rng.random() < 0.75 - 0.35 * progress:
            t = g.phone(h(23.1 + rng.uniform(0, 0.6)), rng.choice([1, 2]), late=True)
            if rng.random() < 0.5:
                g.phone(t + rng.uniform(5, 20) * 60, 1, late=True)
        g.notifications(h(8), h(23.5), rng.randint(60, 120))
    return g


def write(path: Path | None = None, days: int = 30, seed: int = 7) -> tuple[Path, int, int]:
    path = path or cfgmod.DEMO_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    conn = db.connect(path)
    g = generate(days, seed)
    cat, cfg = Categorizer(), cfgmod.config()
    for s in g.sessions:
        if s.device == "phone":
            from .sites import label_for
            s.title = label_for("phone", s.app_id, "", None, cfg)
        elif not s.afk:
            s.site = extract_site(s.app_id, s.title, cfg)
        if not s.afk:
            s.category, s.score = cat.classify(s.device, s.app_id, s.title, s.site, cfg)
    db.upsert_sessions(conn, g.sessions)
    db.insert_phone_events(conn, g.events)
    return path, len(g.sessions), len(g.events)
