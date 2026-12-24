"""Small HTML pieces for the dashboard: the phone app's segmented bar rows."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

CELLS = 40


def lit_cells(value: float, top: float, cells: int) -> int:
    """How many of `cells` squares to light for `value` out of `top`: at least one for any use."""
    if value <= 0 or top <= 0:
        return 0
    return max(1, min(cells, int(value / top * cells + 0.5)))


def cell_bar(lit: int, cells: int = CELLS, color: str = "#ffffff") -> str:
    on = '<i class="on"></i>'
    off = "<i></i>"
    return f'<div class="bar" style="--c:{escape(color, quote=True)}">{on * lit}{off * (cells - lit)}</div>'


@dataclass
class Row:
    label: str
    value: str                  # shown on the right, e.g. "2h 13m"
    frac: float                 # share of the longest bar, 0..1
    color: str
    tag: str = ""               # dim text after the label, e.g. a category
    hint: str = ""              # dim text under the value, e.g. "+12% vs prev"


def rows(items: list[Row]) -> str:
    """Label left, value right, a thin segmented bar under it. Every text field is escaped."""
    out = []
    for r in items:
        tag = f' <span class="tag">{escape(r.tag)}</span>' if r.tag else ""
        hint = f'<span class="hint">{escape(r.hint)}</span>' if r.hint else ""
        out.append(
            f'<div class="tt-row"><div class="top"><span class="name">&#10095; {escape(r.label)}{tag}</span>'
            f'<span class="val">{hint}{escape(r.value)}</span></div>'
            f'{cell_bar(lit_cells(r.frac, 1.0, CELLS), CELLS, r.color)}</div>')
    return "".join(out)
