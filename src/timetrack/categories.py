"""Regex rules mapping app/title/site/package to a category and productivity score."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import config as cfgmod
from .sites import clean_title, extract_site, label_for

UNCATEGORIZED = "Uncategorized"
FIELDS = ("app", "title", "site", "package", "label", "device")


@dataclass
class Category:
    name: str
    score: int
    rules: list[dict[str, re.Pattern]]


class Categorizer:
    def __init__(self, data: dict[str, Any] | None = None):
        data = data if data is not None else cfgmod.categories_config()
        self.categories: list[Category] = []
        for c in data.get("categories", []):
            rules = []
            for rule in c.get("rules", []):
                unknown = set(rule) - set(FIELDS)
                if unknown:
                    raise ValueError(f"category {c['name']!r}: unknown rule field(s) {sorted(unknown)}")
                rules.append({k: re.compile(v, re.IGNORECASE) for k, v in rule.items()})
            self.categories.append(Category(c["name"], int(c.get("score", 0)), rules))
        self.scores = {c.name: c.score for c in self.categories} | {UNCATEGORIZED: 0}

    def match(self, fields: dict[str, str | None]) -> tuple[str, int]:
        for cat in self.categories:
            for rule in cat.rules:
                if all(fields.get(k) is not None and rx.search(fields[k]) for k, rx in rule.items()):
                    return cat.name, cat.score
        return UNCATEGORIZED, 0

    def classify(self, device: str, app_id: str, title: str, site: str | None,
                 cfg: dict[str, Any] | None = None) -> tuple[str, int]:
        phone = device == "phone"
        fields = {
            "device": device,
            "app": None if phone else app_id,
            "package": app_id if phone else None,
            "title": clean_title(title),
            "site": site,
            "label": label_for(device, app_id, title, site, cfg),
        }
        return self.match(fields)


def uncategorized_items(df, n: int = 25) -> list[dict]:
    """Group uncategorized time by what a rule would key on, biggest first.

    Browser pages without a known site are grouped by page title, so the
    suggested rule targets that page rather than all of Firefox.
    """
    from .sites import is_browser
    if df.empty:
        return []
    fields, keys = [], []
    for site, app_id, page, device in zip(df["site"], df["app_id"], df["page"], df["device"]):
        if isinstance(site, str):
            fields.append("site"), keys.append(site)
        elif device == "phone":
            fields.append("package"), keys.append(app_id)
        elif is_browser(app_id):
            fields.append("title"), keys.append(page)
        else:
            fields.append("app"), keys.append(app_id)
    g = df.assign(key=keys, field=fields).groupby(["device", "field", "key"]).agg(
        dur=("dur", "sum"), label=("label", "first"), example=("page", lambda s: s.mode().iat[0]),
    ).sort_values("dur", ascending=False).head(n)
    out = []
    for (device, field, k), r in g.iterrows():
        regex = "^" + re.escape(k) + "$" if field == "title" else re.escape(k)
        out.append({"device": device, "key": k, "label": r.label, "example": r.example or "",
                    "dur": r.dur, "field": field, "regex": regex,
                    "rule": f'{{{field}: "{regex}"}}'})
    return out


def add_rule(category: str, field: str, regex: str, score: int = 0) -> Path:
    """Append a rule to the user's categories.yaml, keeping its comments and layout.

    Creates the user file from the defaults if needed, and a new category
    (with `score`) if the name doesn't exist yet.
    """
    if field not in FIELDS:
        raise ValueError(f"unknown field {field!r}")
    re.compile(regex)
    cfgmod.init_user_config()
    path = cfgmod.CONFIG_DIR / "categories.yaml"
    lines = path.read_text().splitlines()
    escaped = regex.replace("\\", "\\\\").replace('"', '\\"')
    rule = f'      - {{{field}: "{escaped}"}}'
    name_re = re.compile(rf"^\s*-\s*name:\s*['\"]?{re.escape(category)}['\"]?\s*$")
    for i, line in enumerate(lines):
        if name_re.match(line):
            for j in range(i + 1, min(i + 4, len(lines))):
                if lines[j].strip() == "rules:":
                    lines.insert(j + 1, rule)
                    break
            else:
                raise ValueError(f"category {category!r} has no 'rules:' line to append to")
            break
    else:
        lines += ["", f"  - name: {category}", f"    score: {int(score)}", "    rules:", rule]
    path.write_text("\n".join(lines) + "\n")
    cfgmod.reload()
    Categorizer()                      # fail loudly if the file no longer parses
    return path


def recategorize(conn: sqlite3.Connection, categorizer: Categorizer | None = None,
                 cfg: dict[str, Any] | None = None) -> dict[str, int]:
    """Re-derive site/category/score for every non-AFK session. Returns changed counts per category."""
    categorizer = categorizer or Categorizer()
    cfg = cfg or cfgmod.config()
    changed: dict[str, int] = {}
    rows = conn.execute("SELECT id, device, app_id, title, site, category, score FROM sessions "
                        "WHERE afk = 0").fetchall()
    updates = []
    for r in rows:
        site = extract_site(r["app_id"], r["title"], cfg) if r["device"] == "laptop" else r["site"]
        cat, score = categorizer.classify(r["device"], r["app_id"], r["title"], site, cfg)
        if (site, cat, score) != (r["site"], r["category"], r["score"]):
            updates.append((site, cat, score, r["id"]))
            changed[cat] = changed.get(cat, 0) + 1
    conn.executemany("UPDATE sessions SET site=?, category=?, score=? WHERE id=?", updates)
    conn.commit()
    return changed
