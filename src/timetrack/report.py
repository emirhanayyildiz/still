"""`timetrack report`: a weekly markdown report with PNG charts (light theme)."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import config as cfgmod  # noqa: E402
from .insights.engine import WEEKDAYS, Analysis, analyze  # noqa: E402
from .insights.metrics import fmt_dur  # noqa: E402
from .theme import LIGHT as T  # noqa: E402
from .theme import SCORE_NAMES, mpl_style, score_color  # noqa: E402

ICON = {"win": "✔ **Win**", "warn": "▲ **Watch**", "info": "● **Note**"}


def _save(fig, path: Path) -> str:
    fig.tight_layout()
    fig.savefig(path, dpi=144)
    plt.close(fig)
    return path.name


def chart_trend(a: Analysis, out: Path) -> str:
    tr = a.trend
    fig, ax = plt.subplots(figsize=(9, 3.2))
    for col, name, color in (("productive_h", "Productive", T["score"][2]),
                             ("distracting_h", "Distracting", T["score"][-2])):
        ax.scatter(tr["day"], tr[col], s=14, color=color, alpha=0.35, linewidths=0)
        ax.plot(tr["day"], tr[f"{col}_7d"], color=color, lw=2, label=f"{name} (7-day avg)")
        ax.annotate(name, (tr["day"].iloc[-1], tr[f"{col}_7d"].iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=T["ink2"], fontsize=9)
    ax.axvspan(pd.Timestamp(a.first), pd.Timestamp(a.last) + pd.Timedelta(days=1), color=T["grid"], alpha=0.5, lw=0)
    ax.set_title("Productive vs distracting hours per day")
    ax.set_ylabel("hours / day")
    ax.legend(loc="upper left", ncols=2, fontsize=8)
    fig.autofmt_xdate()
    return _save(fig, out / "trend.png")


def chart_top(a: Analysis, out: Path, n: int = 12) -> str:
    top = a.top.head(n).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 0.32 * len(top) + 1))
    bars = ax.barh(top["label"], top["dur"] / 3600, height=0.7,
                   color=[score_color(s, c, T) for s, c in zip(top["score"], top["category"])])
    for b, d in zip(bars, top["dur"]):
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f"  {fmt_dur(d)}", va="center",
                color=T["ink2"], fontsize=8)
    ax.set_title("Top time sinks (colour = productivity)")
    ax.set_xlabel("hours")
    ax.grid(axis="y", visible=False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=T["score"][k]) for k in SCORE_NAMES]
    ax.legend(handles, SCORE_NAMES.values(), loc="lower right", fontsize=7)
    return _save(fig, out / "top.png")


def chart_heatmap(a: Analysis, out: Path) -> str:
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("heat", [(p, c) for p, c in T["heat"]])
    fig, ax = plt.subplots(figsize=(9, 2.8))
    im = ax.imshow(a.heat.values, aspect="auto", cmap=cmap, vmin=0)
    ax.set_yticks(range(7), WEEKDAYS)
    ax.set_xticks(range(0, 24, 2), [f"{(h % 12) or 12}{'a' if h < 12 else 'p'}" for h in range(0, 24, 2)])
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.colorbar(im, ax=ax, label="min/day", fraction=0.025)
    ax.set_title("When distraction happens (avg minutes per day)")
    return _save(fig, out / "heatmap.png")


def chart_deep_work(a: Analysis, out: Path) -> str:
    bd = a.blocks_daily
    fig, ax = plt.subplots(figsize=(9, 2.6))
    ax.bar(pd.to_datetime(bd["day"]), bd["hours"], color=T["score"][2], width=0.7)
    goal = next((g["target"] / 60 for g in a.goals if g["metric"] == "deep_work"), None)
    if goal:
        ax.axhline(goal, color=T["muted"], lw=1)
        ax.text(pd.to_datetime(bd["day"]).iloc[0], goal, f" goal {goal:g} h", va="bottom", color=T["muted"], fontsize=8)
    ax.set_title("Deep work per day (≥25 min uninterrupted)")
    ax.set_ylabel("hours")
    fig.autofmt_xdate()
    return _save(fig, out / "deep_work.png")


def chart_devices(a: Analysis, out: Path) -> str:
    tr = a.trend[a.trend["day"].dt.date >= a.first]
    fig, ax = plt.subplots(figsize=(9, 2.6))
    ax.bar(tr["day"], tr["laptop_h"], color=T["laptop"], width=0.7, label="Laptop")
    ax.bar(tr["day"], tr["phone_h"], bottom=tr["laptop_h"], color=T["phone"], width=0.7, label="Phone",
           edgecolor=T["surface"], linewidth=1)
    ax.set_title("Laptop vs phone")
    ax.set_ylabel("hours")
    ax.legend(loc="upper left", ncols=2, fontsize=8)
    fig.autofmt_xdate()
    return _save(fig, out / "devices.png")


def _delta(v: dict) -> str:
    return "–" if v["change"] is None else f"{v['change']:+.0%}"


def render(a: Analysis, images: dict[str, str], llm_text: str | None = None) -> str:
    c = a.compare
    L = [f"# Weekly report: {a.first:%a %d %b} – {a.last:%a %d %b %Y}", ""]
    if llm_text:
        L += ["> " + llm_text.replace("\n", "\n> "), ""]
    L += ["| per day | this period | previous | change |", "|---|---:|---:|---:|"]
    for k, label in [("total", "Screen time"), ("laptop", "Laptop"), ("phone", "Phone"),
                     ("productive", "Productive"), ("distracting", "Distracting")]:
        L.append(f"| {label} | {fmt_dur(c[k]['cur'])} | {fmt_dur(c[k]['prev'])} | {_delta(c[k])} |")
    L.append(f"| Productivity score | {c['score']['cur']:.0f} | {c['score']['prev']:.0f} | "
             f"{c['score']['cur'] - c['score']['prev']:+.0f} |")
    L += ["", "## Insights", ""]
    L += [f"- {ICON[card.kind]} · {card.title}: {card.text}" for card in a.cards]
    if a.suggestions:
        L += ["", "## Try this week", ""]
        L += [f"{i}. {s}" for i, s in enumerate(a.suggestions, 1)]
    L += ["", "## Trends", "", f"![trend]({images['trend']})", "", f"![devices]({images['devices']})", "",
          "## Where the time went", "", f"![top]({images['top']})", "",
          "| app / site | category | time | vs prev |", "|---|---|---:|---:|"]
    for r in a.top.head(15).itertuples():
        L.append(f"| {r.label} | {r.category} | {fmt_dur(r.dur)} | "
                 f"{'new' if r.change is None else f'{r.change:+.0%}'} |")
    L += ["", "## When you slip", "", f"![heatmap]({images['heatmap']})", ""]
    if not a.doom.empty:
        L += ["**Doomscroll sessions**", "", "| when | length | app | device |", "|---|---:|---|---|"]
        for r in a.doom.sort_values("minutes", ascending=False).head(8).itertuples():
            L.append(f"| {r.start:%a %H:%M} | {fmt_dur(r.minutes * 60)} | {r.main} | {r.device} |")
        L.append("")
    L += ["## Focus", "", f"![deep work]({images['deep_work']})", ""]
    if not a.switching.empty:
        sw = a.switching
        L.append(f"Context switches: {sw['switches'].sum() / max(sw['active_h'].sum(), 1e-9):.0f} per active "
                 f"hour; median uninterrupted stretch {sw['median_stretch_min'].median():.1f} min.")
    L += ["", "## Goals", "", "| goal | days met | streak | best |", "|---|---:|---:|---:|"]
    for g in a.goals:
        L.append(f"| {g['name']} | {sum(g['met'])}/{len(g['met'])} | {g['streak']} | {g['best']} |")
    L += ["", f"<sub>Generated locally by timetrack. Data: {cfgmod.db_path()}</sub>", ""]
    return "\n".join(L)


def build(conn: sqlite3.Connection, last: date, days: int = 7, out_dir: Path | None = None,
          llm: bool = False) -> Path:
    first = last - timedelta(days=days - 1)
    a = analyze(conn, first, last, history_days=28)
    iso = last.isocalendar()
    out = out_dir or cfgmod.REPORTS_DIR / f"{iso.year}-W{iso.week:02d}"
    out.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(mpl_style(T)):
        images = {"trend": chart_trend(a, out), "top": chart_top(a, out), "heatmap": chart_heatmap(a, out),
                  "deep_work": chart_deep_work(a, out), "devices": chart_devices(a, out)}
    text = None
    if llm:
        from .insights.llm import summarize
        text = summarize(a)
    path = out / "report.md"
    path.write_text(render(a, images, text))
    return path
