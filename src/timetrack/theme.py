"""Chart colors and chrome (validated with the dataviz palette validator).

The dashboard is dark and follows the phone app: white and grey marks on black, with one
red-orange hue for the distracting arm of the productivity score. The PNG report is light and
keeps its diverging blue <-> red scale (each arm validated as a one-hue ramp).
"""

from __future__ import annotations

DARK = {
    # The phone app's palette (app/lib/ui/theme.dart): black, white, greys; one red-orange hue for the
    # distracting arm. Laptop is grey and phone is white, as in the phone's day meter.
    "surface": "#000000", "page": "#000000", "ink": "#e9e9ea", "ink2": "#8b8b90",
    "muted": "#6e6e73", "grid": "#111113", "axis": "#2a2a2e",
    "laptop": "#8b8b90", "phone": "#ffffff",
    "score": {2: "#ffffff", 1: "#bdbdc1", 0: "#6e6e73", -1: "#b5473f", -2: "#ff6a5e"},
    "uncat": "#3a3a3e",
    "heat": [[0.0, "#0a0a0b"], [0.35, "#4a1f1c"], [0.7, "#b5473f"], [1.0, "#ff6a5e"]],
    "heat_mono": [[0.0, "#0a0a0b"], [0.5, "#6e6e73"], [1.0, "#ffffff"]],
    "cell": "#1a1a1c", "dim": "#47474b",
    "good": "#ffffff", "bad": "#ff6a5e",
}

LIGHT = {
    "surface": "#fcfcfb", "page": "#f9f9f7", "ink": "#0b0b0b", "ink2": "#52514e",
    "muted": "#898781", "grid": "#e1e0d9", "axis": "#c3c2b7",
    "laptop": "#2a78d6", "phone": "#eb6834",
    "score": {2: "#256abf", 1: "#86b6ef", 0: "#c3c2b7", -1: "#f09c9b", -2: "#d23f3e"},
    "uncat": "#dcdbd5",
    "heat": [[0.0, "#fcfcfb"], [0.35, "#f6c9c8"], [0.7, "#e26b6a"], [1.0, "#b8302f"]],
    "good": "#006300", "bad": "#d23f3e",
}

SCORE_NAMES = {2: "Very productive", 1: "Productive", 0: "Neutral", -1: "Distracting", -2: "Very distracting"}
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
MONO = '"JetBrains Mono", ui-monospace, "DejaVu Sans Mono", monospace'


def score_color(score: int | float, category: str | None = None, t: dict = DARK) -> str:
    if category == "Uncategorized":
        return t["uncat"]
    return t["score"][max(-2, min(2, int(round(score))))]


def plotly_layout(t: dict = DARK, **kw) -> dict:
    """Recessive chrome on black: hairline grid, no dashed rules, JetBrains Mono (as the phone app)."""
    axis = dict(gridcolor=t["grid"], linecolor=t["axis"], zeroline=False, tickfont=dict(color=t["muted"]),
                title=dict(font=dict(color=t["ink2"])))
    base = dict(
        paper_bgcolor=t["surface"], plot_bgcolor=t["surface"],
        font=dict(family=MONO, color=t["ink"], size=12),
        margin=dict(l=10, r=10, t=40, b=10),
        hoverlabel=dict(font_family=MONO, bgcolor=t["surface"], bordercolor=t["axis"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, font=dict(color=t["ink2"])),
        xaxis=axis, yaxis=axis, bargap=0.25,
    )
    base.update(kw)
    if isinstance(base.get("title"), str):             # a quiet upper-case label, left-aligned like the phone's
        base["title"] = dict(text=base["title"].upper(), x=0, xref="paper", font=dict(size=11, color=t["muted"]))
    return base


def mpl_style(t: dict = LIGHT) -> dict:
    return {
        "figure.facecolor": t["surface"], "axes.facecolor": t["surface"], "savefig.facecolor": t["surface"],
        "axes.edgecolor": t["axis"], "axes.labelcolor": t["ink2"], "axes.grid": True,
        "grid.color": t["grid"], "grid.linewidth": 0.8, "grid.linestyle": "-",
        "xtick.color": t["muted"], "ytick.color": t["muted"], "text.color": t["ink"],
        "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 2,
        "font.family": "sans-serif", "font.size": 10, "axes.titleweight": "bold", "axes.titlesize": 12,
        "axes.titlelocation": "left", "legend.frameon": False,
    }
