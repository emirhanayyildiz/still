"""Segmented bar rows for the dashboard (same cell maths as the phone app's litCells)."""

import re

import pytest

from timetrack.dashboard import bits


@pytest.mark.parametrize("value,top,cells,want", [
    (0, 10, 28, 0), (5, 0, 28, 0), (-3, 10, 28, 0),     # nothing used -> nothing lit
    (1, 1000, 28, 1),                                   # any use lights at least one cell
    (10, 10, 28, 28), (20, 10, 28, 28),                 # full and clamped
    (5, 10, 28, 14), (1, 8, 4, 1), (3, 8, 4, 2),        # halves round up like the phone
])
def test_lit_cells(value, top, cells, want):
    assert bits.lit_cells(value, top, cells) == want


def test_cell_bar_lights_the_first_n_cells_in_the_given_colour():
    html = bits.cell_bar(3, cells=5, color="#ff0000")
    assert html.count("<i") == 5
    assert html.count('class="on"') == 3
    assert "--c:#ff0000" in html


def test_rows_escape_labels_and_hints():
    html = bits.rows([bits.Row(label="<script>alert(1)</script>", value="1h", frac=0.5, color="#fff",
                               tag="a&b", hint='x" onmouseover="y')])
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "a&amp;b" in html
    assert 'onmouseover="y' not in html           # the quote is escaped, so it cannot open an attribute


def test_rows_longest_bar_is_full_and_empty_list_is_empty():
    html = bits.rows([bits.Row("a", "2h", 1.0, "#fff"), bits.Row("b", "1h", 0.5, "#fff")])
    lit = [m.count('class="on"') for m in re.findall(r'<div class="bar"[^>]*>(.*?)</div>', html, re.DOTALL)]
    assert lit == [bits.CELLS, round(bits.CELLS / 2)]
    assert bits.rows([]) == ""


def test_dashboard_command_serves_the_font_and_sets_the_black_theme():
    from timetrack.cli import dashboard_command
    cmd = dashboard_command("app.py", 8123, demo=True)
    assert cmd[cmd.index("--server.port") + 1] == "8123"
    assert cmd[cmd.index("--server.enableStaticServing") + 1] == "true"
    assert cmd[cmd.index("--theme.backgroundColor") + 1] == "#000000"
    assert cmd[-2:] == ["--", "--demo"]
    assert "--demo" not in dashboard_command("app.py", 8501, demo=False)
