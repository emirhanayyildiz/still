from timetrack import db
from timetrack.demo import write
from timetrack.insights import data
from timetrack.report import build


def test_report_writes_markdown_and_charts(tmp_path):
    path, _, _ = write(tmp_path / "demo.db", days=14, seed=2)
    out = build(db.connect(path), data.today(), 7, tmp_path / "r")
    text = out.read_text()
    assert text.startswith("# Weekly report")
    assert "## Try this week" in text and "| Productivity score |" in text
    for png in ("trend", "top", "heatmap", "deep_work", "devices"):
        assert (tmp_path / "r" / f"{png}.png").stat().st_size > 5000
        assert f"({png}.png)" in text
