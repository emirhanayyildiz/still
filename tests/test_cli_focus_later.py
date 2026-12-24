"""`timetrack focus` and `timetrack later` against a throwaway database."""

import subprocess

import pytest
from typer.testing import CliRunner

from timetrack import config as cfgmod
from timetrack import db
from timetrack.cli import app


@pytest.fixture(autouse=True)
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(cfgmod, "db_path", lambda demo=False: tmp_path / "t.db")
    return db.connect(tmp_path / "t.db")


@pytest.fixture
def opened(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    return calls


def run(*args):
    out = CliRunner().invoke(app, list(args))
    return out


def test_focus_records_start_and_source(conn):
    out = run("focus")
    assert out.exit_code == 0, out.output
    started, until = float(db.get_meta(conn, "focus_started")), float(db.get_meta(conn, "focus_until"))
    assert until - started == 50 * 60
    assert db.get_meta(conn, "focus_source") == "cli"
    assert "left" in run("focus", "--status").output
    assert "stopped" in run("focus", "--stop").output
    assert db.get_meta(conn, "focus_until") == "" and float(db.get_meta(conn, "focus_stopped_at")) >= started


def test_later_list_done_and_open(conn, opened):
    a = db.add_later(conn, "https://example.com/a", 100.0)
    b = db.add_later(conn, "buy [bold]milk[/]", 200.0)
    out = run("later").output
    assert out.index("buy [bold]milk[/]") < out.index("https://example.com/a")
    assert run("later", "open", str(a)).exit_code == 0
    assert opened == [["xdg-open", "https://example.com/a"]]
    out = run("later", "open", str(b))
    assert "buy [bold]milk[/]" in out.output and len(opened) == 1          # text is printed, not opened
    assert run("later", "done", str(a)).exit_code == 0
    assert "example.com" not in run("later").output
    assert run("later", "done", str(a)).exit_code == 1
    assert run("later", "open", "999").exit_code == 1


@pytest.mark.parametrize("text", ["javascript:alert(1)", "file:///etc/passwd", "https://a.b c"])
def test_later_open_never_opens_non_web_links(conn, opened, text):
    item = db.add_later(conn, text, 1.0)
    run("later", "open", str(item))
    assert opened == []


def test_later_empty(conn):
    assert "nothing saved" in run("later").output
