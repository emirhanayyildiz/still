"""`timetrack` command line."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from . import config as cfgmod
from . import db
from .insights import data, metrics
from .insights.metrics import fmt_dur

app = typer.Typer(help="Local-only screen-time tracker and insights.", no_args_is_help=True,
                  add_completion=False)
config_app = typer.Typer(help="Configuration files.", no_args_is_help=True)
app.add_typer(config_app, name="config")
console = Console()

_state = {"demo": False}


@app.callback()
def _main(demo: Annotated[bool, typer.Option("--demo", help="Use the demo database.")] = False):
    _state["demo"] = demo


def _conn():
    return db.connect(cfgmod.db_path(_state["demo"]))


def _score_style(score: float) -> str:
    return "green" if score > 0 else "red" if score < 0 else "white"


def _change(c) -> str:
    if c is None or c != c:                      # None or NaN
        return "[dim]new[/]"
    style = "red" if c > 0.1 else "green" if c < -0.1 else "dim"
    return f"[{style}]{c:+.0%}[/]"


def _summary_line(df) -> str:
    t = metrics.totals(df)
    return (f"[bold]{fmt_dur(t['total'])}[/] total  ·  laptop {fmt_dur(t['laptop'])}  ·  "
            f"phone {fmt_dur(t['phone'])}  ·  [green]productive {fmt_dur(t['productive'])}[/]  ·  "
            f"[red]distracting {fmt_dur(t['distracting'])}[/]  ·  score [bold]{t['score']:.0f}[/]/100")


def _top_table(df, prev, by: str, title: str, n: int = 15) -> Table:
    tbl = Table(title=title, title_justify="left", header_style="bold cyan")
    tbl.add_column(by.capitalize() if by != "label" else "App / site")
    if by != "category":
        tbl.add_column("Category")
    tbl.add_column("Time", justify="right")
    tbl.add_column("Share", justify="right")
    tbl.add_column("vs prev", justify="right")
    for r in metrics.top(df, by, prev, n).itertuples():
        row = [str(getattr(r, by))]
        if by != "category":
            row.append(f"[{_score_style(r.score)}]{r.category}[/]")
        row += [fmt_dur(r.dur), f"{r.share:.0%}", _change(r.change)]
        tbl.add_row(*row)
    return tbl


def _period(days: int, end_day: date | None = None):
    last = end_day or data.today()
    first = last - timedelta(days=days - 1)
    return first, last


class By(str, Enum):
    app = "app"
    site = "site"
    category = "category"


_BY_COL = {"app": "label", "site": "site", "category": "category"}


# ---------------------------------------------------------------- collector
@app.command()
def daemon(verbose: Annotated[bool, typer.Option("-v")] = False):
    """Run the laptop collector in the foreground (systemd runs this)."""
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    from .collector.daemon import main as run
    run(cfgmod.db_path(_state["demo"]))


@app.command("install-service")
def install_service(phone: Annotated[bool, typer.Option("--phone", help="Also sync the phone through the relay (run `timetrack pair` first)")] = False,
                    report: Annotated[bool, typer.Option("--report/--no-report",
                                                         help="Weekly report every Sunday 21:00")] = True):
    """Install and start the systemd --user collector service (+ optional timers)."""
    from . import service
    console.print(f"timetrack.service: [bold]{service.install(phone, report)}[/]")
    if report:
        console.print("timetrack-report.timer enabled (Sunday 21:00)")
    if phone:
        console.print("timetrack-relay.service enabled (phone sync through the relay; "
                      "the old ADB/Bluetooth units are removed)")


@app.command("install-launcher")
def install_launcher():
    """Add timetrack to the app launcher (opens the dashboard)."""
    import sys
    from pathlib import Path
    path = Path.home() / ".local/share/applications/timetrack.desktop"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "[Desktop Entry]\nType=Application\nName=timetrack\nGenericName=Screen time\n"
        "Comment=Where your time goes: laptop + phone\n"
        f"Exec={sys.executable} -m timetrack dashboard --open\n"
        "Icon=org.gnome.Settings-time-symbolic\nTerminal=false\nCategories=Utility;\n")
    console.print(f"added {path} — search “timetrack” in your launcher")


@app.command("app")
def app_cmd(port: Annotated[int, typer.Option("--port", help="Dashboard port")] = 8501):
    """Open the dashboard in its own app window (chrome --app); starts the dashboard if it is not running."""
    from . import desktop
    try:
        console.print(f"opened [bold]{desktop.open_app(port, _state['demo'])}[/] as an app window")
    except RuntimeError as e:
        console.print(f"[red]{e}[/]")
        raise typer.Exit(1)


@app.command("install-app")
def install_app(apps_dir: Annotated[Path | None, typer.Option(help="Where the .desktop file goes")] = None,
                icons_dir: Annotated[Path | None, typer.Option(help="Icon theme root for the app icon")] = None):
    """Add 'still' to the app launcher (replaces the install-launcher entry) with its icon; opens as an app window."""
    from . import desktop
    entry = desktop.install(apps_dir or desktop.APPS_DIR, icons_dir or desktop.ICONS_DIR)
    console.print(f"added {entry}: search “still” in your launcher, or run [bold]timetrack app[/]")


@app.command("uninstall-service")
def uninstall_service():
    """Stop and remove the systemd --user collector service."""
    from . import service
    service.uninstall()
    console.print("timetrack.service removed")


@app.command()
def status():
    """Collector state and the session being recorded right now."""
    from . import service
    conn = _conn()
    console.print(f"service: [bold]{service.status()}[/]   db: {cfgmod.db_path(_state['demo'])}")
    hb = db.get_meta(conn, "heartbeat")
    if hb:
        console.print(f"last flush: {fmt_dur(time.time() - float(hb))} ago")
    row = conn.execute("SELECT * FROM sessions WHERE open=1 ORDER BY start_ts DESC LIMIT 1").fetchone()
    if row:
        kind = "AFK" if row["afk"] else row["category"]
        console.print(f"now: [bold]{row['app_id']}[/] — {row['title'][:70]}  ({kind}, "
                      f"{fmt_dur(row['end_ts'] - row['start_ts'])}+)")
    n = conn.execute("SELECT COUNT(*), MIN(start_ts) FROM sessions").fetchone()
    if n[0]:
        console.print(f"{n[0]} sessions since {datetime.fromtimestamp(n[1]):%Y-%m-%d %H:%M}")
    _sync_status(conn)


def _sync_status(conn) -> None:
    """Phone and relay lines of `status`."""
    from .relay import pairing
    from .relay import service as relay_service
    now = time.time()
    active = {a.key for a in relay_service.alerts(conn, cfgmod.config(), now)}
    last = relay_service._meta_ts(conn, "phone_last_sync")
    style = "red" if "phone_stale" in active else "default"
    console.print(f"phone: [{style}]" + (f"last sync {fmt_dur(now - last)} ago" if last else "no sync yet") + "[/]")
    ok = relay_service._meta_ts(conn, "relay_last_ok")
    if not pairing.RELAY_FILE.exists():
        console.print("relay: not paired")
    elif "relay_unreachable" in active:
        console.print(f"relay: [red]unreachable for {fmt_dur(now - ok)}[/]")
    elif ok is not None:
        console.print(f"relay: ok {fmt_dur(now - ok)} ago")
    stuck = relay_service.quarantined(conn)
    if stuck:
        console.print(f"[yellow]quarantined blobs: {len(stuck)} (run timetrack relay retry)[/]")


# ---------------------------------------------------------------- export
@app.command()
def export(out: str, days: Annotated[int, typer.Option("--days", "-d")] = 30,
           afk: Annotated[bool, typer.Option("--afk", help="Include AFK/locked sessions")] = False):
    """Export sessions to CSV or JSON (chosen by the file extension)."""
    from pathlib import Path
    first, last = _period(days)
    df = data.load(_conn(), *data.period_bounds(first, last), include_afk=afk)
    df = df.assign(start=df["start"].astype(str), end=df["end"].astype(str), day=df["day"].astype(str))
    cols = ["start", "end", "dur", "device", "app_id", "label", "title", "site", "category", "score", "afk", "detail"]
    p = Path(out).expanduser()
    if p.suffix == ".json":
        df[cols].to_json(p, orient="records", indent=1, force_ascii=False)
    else:
        df[cols].to_csv(p, index=False)
    console.print(f"exported {len(df)} sessions ({first} – {last}) to {p}")


# ---------------------------------------------------------------- reports
@app.command()
def today(day: Annotated[str | None, typer.Option(help="YYYY-MM-DD")] = None,
          n: Annotated[int, typer.Option("-n")] = 15):
    """Today's screen time by app/site, compared with yesterday."""
    d = date.fromisoformat(day) if day else data.today()
    conn = _conn()
    df = data.load(conn, *data.day_bounds(d))
    prev = data.load(conn, *data.day_bounds(d - timedelta(days=1)))
    console.print(f"[bold]{d:%A %d %b}[/]  " + _summary_line(df))
    console.print(_top_table(df, prev, "label", "Top apps & sites (vs yesterday)", n))
    console.print(_top_table(df, prev, "category", "Categories"))


@app.command()
def week(n: Annotated[int, typer.Option("-n")] = 15):
    """The last 7 days, compared with the 7 before."""
    first, last = _period(7)
    conn = _conn()
    df = data.load(conn, *data.period_bounds(first, last))
    prev = data.load(conn, *data.period_bounds(first - timedelta(days=7), first - timedelta(days=1)))
    console.print(f"[bold]{first:%d %b} – {last:%d %b}[/]  " + _summary_line(df))
    tbl = Table(title="Daily", title_justify="left", header_style="bold cyan")
    for c in ("Day", "Total", "Laptop", "Phone", "Productive", "Distracting", "Score"):
        tbl.add_column(c, justify="right" if c != "Day" else "left")
    for r in metrics.daily(df).itertuples():
        tbl.add_row(f"{r.day:%a %d}", fmt_dur(r.total_h * 3600), fmt_dur(r.laptop_h * 3600),
                    fmt_dur(r.phone_h * 3600), f"[green]{fmt_dur(r.productive_h * 3600)}[/]",
                    f"[red]{fmt_dur(r.distracting_h * 3600)}[/]", f"{r.score:.0f}")
    console.print(tbl)
    console.print(_top_table(df, prev, "label", "Top apps & sites (vs previous 7 days)", n))
    console.print(_top_table(df, prev, "category", "Categories"))


@app.command("top")
def top_cmd(by: Annotated[By, typer.Option("--by")] = By.app,
            days: Annotated[int, typer.Option("--days", "-d")] = 7,
            n: Annotated[int, typer.Option("-n")] = 20,
            device: Annotated[str | None, typer.Option(help="laptop | phone")] = None):
    """Ranked time sinks with % change vs the previous period of equal length."""
    first, last = _period(days)
    conn = _conn()
    df = data.load(conn, *data.period_bounds(first, last), device=device)
    prev = data.load(conn, *data.period_bounds(first - timedelta(days=days), first - timedelta(days=1)),
                     device=device)
    col = _BY_COL[by.value]
    if col == "site":
        df, prev = df[df["site"].notna()], prev[prev["site"].notna()]
    console.print(_top_table(df, prev, col, f"Top by {by.value}, last {days} day(s)", n))


# ---------------------------------------------------------------- phone
def _print_import(res, what: str) -> None:
    span = ""
    if res.first:
        span = (f" covering {datetime.fromtimestamp(res.first):%d %b %H:%M} – "
                f"{datetime.fromtimestamp(res.last):%d %b %H:%M}")
    console.print(f"{what}: [bold]{res.new}[/] new sessions, {res.updated} extended, "
                  f"{res.events} new events (unlocks/screen/notifications){span}")


@app.command("phone-sync")
def phone_sync(save_raw: Annotated[str | None, typer.Option(help="Also save the raw dumpsys text here")] = None,
               quiet: Annotated[bool, typer.Option("--quiet", "-q", help="No error if phone unreachable")] = False):
    """Pull usage history from the phone over (wireless) ADB."""
    from pathlib import Path

    from .phone import adb
    from .phone.sync import sync_adb
    try:
        res = sync_adb(_conn(), save_raw=Path(save_raw) if save_raw else None)
    except adb.AdbError as e:
        if quiet:
            raise typer.Exit(0)
        console.print(f"[red]phone-sync failed:[/] {e}")
        raise typer.Exit(1)
    _print_import(res, f"synced {res.device}")


@app.command("phone-watch")
def phone_watch(verbose: Annotated[bool, typer.Option("-v")] = False):
    """Sync whenever the phone is reachable (USB or wireless ADB); systemd runs this."""
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    from .phone.watch import main as run
    run(cfgmod.db_path(_state["demo"]))


@app.command("phone-bt")
def phone_bt(verbose: Annotated[bool, typer.Option("-v")] = False):
    """Receive uploads from the timetrack phone app over Bluetooth; systemd runs this."""
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    from .phone.bt_receiver import main as run
    run(cfgmod.db_path(_state["demo"]))


@app.command("phone-pair")
def phone_pair(new: Annotated[bool, typer.Option("--new", help="Generate a new code (old one stops working)")] = False):
    """Show the pairing code to type into the phone app."""
    from .phone import bt_receiver as bt
    if new and bt.TOKEN_FILE.exists():
        bt.TOKEN_FILE.unlink()
    code = bt.token(create=True)
    console.print(f"pairing code: [bold]{code}[/]   (stored in {bt.TOKEN_FILE}, never committed)")
    console.print(f"laptop Bluetooth: {bt.adapter_address() or 'unknown'}")
    console.print("1. Pair phone and laptop once in normal Bluetooth settings (bluetoothctl: power on, "
                  "discoverable on; then pair from the phone).\n"
                  "2. In the timetrack phone app: pick this laptop, enter the code, tap Sync now.")


@app.command("phone-view")
def phone_view(port: Annotated[int, typer.Option("--port")] = 8501):
    """Open the dashboard on the phone's browser through the USB/ADB tunnel (no Wi-Fi exposure)."""
    import socket

    from . import config as _c  # noqa: F401
    from .phone import adb
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", port)) != 0:
            console.print("[red]dashboard isn't running[/]: open it from the launcher or `timetrack dashboard`")
            raise typer.Exit(1)
    try:
        serial = adb.connect(cfgmod.config().get("phone", {}).get("adb_serial", ""))
        adb._adb("-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}")
        adb.shell(serial, "am", "start", "-a", "android.intent.action.VIEW", "-d", f"http://localhost:{port}")
    except adb.AdbError as e:
        console.print(f"[red]phone-view failed:[/] {e}")
        raise typer.Exit(1)
    console.print(f"opened http://localhost:{port} on the phone (tunnel lasts until the cable is unplugged)")


@app.command("phone-import")
def phone_import(path: str):
    """Import an aw-android JSON export or a saved `dumpsys usagestats` text file."""
    from pathlib import Path

    from .phone.sync import import_aw, import_dump
    p = Path(path).expanduser()
    is_json = p.suffix == ".json" or p.read_text(errors="replace").lstrip().startswith("{")
    res = (import_aw if is_json else import_dump)(_conn(), p)
    _print_import(res, f"imported {p.name}")


# ---------------------------------------------------------------- relay
@app.command("pair")
def pair_cmd(new: Annotated[bool, typer.Option("--new", help="Replace the mailbox and keys (re-pair the phone)")] = False,
             relay_url: Annotated[str | None, typer.Option(help="Relay address (remembered)")] = None,
             enroll_key: Annotated[str | None, typer.Option(help="Relay enroll key (remembered)")] = None):
    """Pair the phone with this laptop through the relay: shows a QR code to scan."""
    import io

    import segno

    from .relay import pairing
    from .relay.client import RelayError
    try:
        existing = pairing.load()
        rc = pairing.pair(relay_url, enroll_key, new, conn=_conn())
    except (ValueError, RelayError) as e:
        console.print(f"[red]pair failed:[/] {escape(str(e))}")
        raise typer.Exit(1)
    if existing and not new and (relay_url or enroll_key):
        console.print("[yellow]already paired: --relay-url and --enroll-key only apply with --new[/]")
    uri = pairing.pairing_uri(rc)
    qr = segno.make(uri)
    png = io.BytesIO()
    qr.save(png, kind="png", scale=8)
    png_path = cfgmod.DATA_DIR / "pair.png"
    pairing.write_private(png_path, png.getvalue())
    console.print("Scan this in the timetrack phone app. It holds your data key: don't share it.")
    qr.terminal(compact=True)
    print(uri)                                    # plain print: rich would wrap it
    console.print(f"QR also saved to {png_path}", soft_wrap=True, markup=False)


relay_app = typer.Typer(help="Phone sync through the relay; with no subcommand, run the service (systemd runs this).")
app.add_typer(relay_app, name="relay")


@relay_app.callback(invoke_without_command=True)
def relay_cmd(ctx: typer.Context, verbose: Annotated[bool, typer.Option("-v")] = False):
    if ctx.invoked_subcommand:
        return
    import asyncio

    from .relay import service
    service.configure_logging(verbose)
    try:
        asyncio.run(service.run(cfgmod.db_path(_state["demo"])))
    except KeyboardInterrupt:
        pass


@relay_app.command("retry")
def relay_retry():
    """Try the quarantined uploads again (after fixing a key or updating timetrack)."""
    from .relay import pairing, service
    try:
        rc = pairing.load()
    except ValueError as e:
        console.print(f"[red]retry failed:[/] {escape(str(e))}")
        raise typer.Exit(1)
    if rc is None:
        console.print("[red]not paired:[/] run `timetrack pair`")
        raise typer.Exit(1)
    ok, failing = service.retry_quarantined(_conn(), rc, cfgmod.config())
    console.print(f"{ok} re-ingested, {failing} still failing"
                  + (f" (files in {service.quarantine_dir()})" if failing else ""))


@app.command()
def refresh():
    """Fetch the phone's waiting uploads and publish a fresh summary now."""
    from .relay import service
    from .relay.client import RelayError
    try:
        n, _ = service.sync_round(cfgmod.db_path(_state["demo"]), publish=True)
    except service.NotPaired as e:
        console.print(f"[red]{escape(str(e))}[/]")
        raise typer.Exit(1)
    except (RelayError, ValueError) as e:
        console.print(f"[red]refresh failed:[/] {escape(str(e))}")
        raise typer.Exit(1)
    console.print(f"{n} upload{'' if n == 1 else 's'} ingested, snapshot published")
    stuck = service.quarantined(_conn())
    if stuck:
        console.print(f"[yellow]quarantined uploads: {len(stuck)}[/] (run `timetrack relay retry`)")


# ---------------------------------------------------------------- focus / bar
@app.command()
def focus(minutes: Annotated[int, typer.Argument(help="Session length")] = 50,
          stop: Annotated[bool, typer.Option("--stop", help="End the running session")] = False,
          show: Annotated[bool, typer.Option("--status", help="Only show the running session")] = False):
    """Start a focus session: the collector alerts when a distracting app gets focus."""
    from .relay import remote
    conn = _conn()
    now = time.time()
    until = db.get_meta(conn, "focus_until")
    left = float(until) - now if until else 0
    if stop:
        remote.stop_focus(conn, now)
        console.print("focus session stopped" if left > 0 else "no focus session running")
        return
    if show or left > 0:
        console.print(f"focus session: {fmt_dur(left)} left" if left > 0 else "no focus session running")
        return
    end = remote.start_focus(conn, now, minutes, "cli")
    console.print(f"focus session started: {minutes} min (ends {datetime.fromtimestamp(end, data.local_tz()):%H:%M}). "
                  "Distracting apps trigger a notification; `timetrack focus --stop` to end.")


# ---------------------------------------------------------------- later
later_app = typer.Typer(help="Things saved for later (from the phone's share sheet); with no subcommand, list them.")
app.add_typer(later_app, name="later")


@later_app.callback(invoke_without_command=True)
def later_list(ctx: typer.Context):
    """List the items still waiting, newest first."""
    if ctx.invoked_subcommand:
        return
    rows = db.later_waiting(_conn())
    if not rows:
        console.print("nothing saved for later")
        return
    for r in rows:
        when = datetime.fromtimestamp(r["added_at"], data.local_tz()).strftime("%d %b %H:%M")
        console.print(f"[bold]{r['id']:>4}[/]  [dim]{when}[/]  {escape(r['text'])}", soft_wrap=True)


@later_app.command("done")
def later_done(item_id: Annotated[int, typer.Argument(metavar="ID")]):
    """Mark an item done."""
    if not db.later_done(_conn(), item_id, time.time()):
        console.print(f"no waiting item {item_id}")
        raise typer.Exit(1)
    console.print(f"done: {item_id}")


@later_app.command("open")
def later_open(item_id: Annotated[int, typer.Argument(metavar="ID")]):
    """Open an item's link in the browser (plain http/https only); other text is printed."""
    import subprocess

    from .relay.remote import _LINK
    row = db.later_get(_conn(), item_id)
    if row is None:
        console.print(f"no item {item_id}")
        raise typer.Exit(1)
    text = row["text"].strip()
    if _LINK.fullmatch(text):
        subprocess.run(["xdg-open", text], check=False)
        console.print(f"opened {escape(text)}")
    else:
        print(row["text"])


@app.command()
def bar(fmt: Annotated[str, typer.Option("--format", help="json (waybar-style) | text")] = "json"):
    """One-line status for a panel/bar: today's productive, distracting, score, short-form."""
    import json

    from .insights.engine import short_form
    d = data.today()
    conn = _conn()
    df = data.load(conn, *data.day_bounds(d))
    t = metrics.totals(df)
    sf = short_form(df)["dur"].sum()
    text = f"▲{fmt_dur(t['productive'])} ▼{fmt_dur(t['distracting'])} · {t['score']:.0f}"
    if sf >= 60:
        text += f" · shorts {fmt_dur(sf)}"
    from .relay.service import alerts
    warnings = alerts(conn, cfgmod.config(), time.time())
    if warnings:
        text = "⚠ " + text
    if fmt == "text":
        print(text)
        return
    cls = "warning" if warnings else "good" if t["score"] >= 60 else "bad" if t["score"] < 40 else "ok"
    top = metrics.top(df, "label", n=5)
    tip = "\n".join([*(f"⚠ {a.title}: {a.body}" for a in warnings),
                     *(f"{r.label}: {fmt_dur(r.dur)}" for r in top.itertuples())])
    print(json.dumps({"text": text, "tooltip": tip, "class": cls, "percentage": round(t["score"])}))


# ---------------------------------------------------------------- categories
@app.command()
def recategorize():
    """Re-apply categories.yaml (and site rules) to all stored sessions."""
    from .categories import Categorizer, recategorize as run
    cfgmod.reload()
    changed = run(_conn(), Categorizer())
    if not changed:
        console.print("nothing changed")
    for cat, n in sorted(changed.items(), key=lambda kv: -kv[1]):
        console.print(f"{n:6d} → {cat}")


@app.command()
def uncategorized(days: Annotated[int, typer.Option("--days", "-d")] = 30,
                  n: Annotated[int, typer.Option("-n")] = 25):
    """Biggest uncategorized items, with a ready-to-paste rule for each."""
    first, last = _period(days)
    df = data.load(_conn(), *data.period_bounds(first, last))
    df = df[df["category"] == "Uncategorized"]
    tbl = Table(title=f"Top uncategorized, last {days} days (add rules to {cfgmod.CONFIG_DIR}/categories.yaml)",
                title_justify="left", header_style="bold cyan")
    for c in ("Device", "App / site", "Example title", "Time", "Suggested rule"):
        tbl.add_column(c, justify="right" if c == "Time" else "left", overflow="fold")
    from .categories import uncategorized_items
    for item in uncategorized_items(df, n):
        tbl.add_row(item["device"], item["label"], item["example"][:50], fmt_dur(item["dur"]), item["rule"])
    console.print(tbl)


# ---------------------------------------------------------------- insights
_CARD_STYLE = {"win": ("green", "✔"), "warn": ("yellow", "▲"), "info": ("cyan", "●")}


@app.command()
def insights(days: Annotated[int, typer.Option("--days", "-d")] = 7,
             llm: Annotated[bool, typer.Option("--llm", help="Add a summary from the local Ollama model")] = False):
    """Plain-English insight cards and suggestions for the last N days."""
    from rich.panel import Panel

    from .insights.engine import WEEKDAYS, analyze
    first, last = _period(days)
    a = analyze(_conn(), first, last)
    console.print(f"[bold]Insights {first:%d %b} – {last:%d %b}[/]  " + _summary_line(a.df))
    for c in a.cards:
        color, icon = _CARD_STYLE[c.kind]
        console.print(f"[{color}]{icon} [bold]{c.title}[/bold][/]  {c.text}")
    if a.suggestions:
        console.print(Panel("\n".join(f"{i}. {s}" for i, s in enumerate(a.suggestions, 1)),
                            title="Try this week", title_align="left", border_style="magenta"))

    if not a.blocks.empty:
        tbl = Table(title="Deep work per day", title_justify="left", header_style="bold cyan")
        for c in ("Day", "Blocks", "Hours", "Longest"):
            tbl.add_column(c, justify="right" if c != "Day" else "left")
        for r in a.blocks_daily.itertuples():
            tbl.add_row(f"{r.day:%a %d}", str(int(r.blocks)), fmt_dur(r.hours * 3600), fmt_dur(r.longest_min * 60))
        console.print(tbl)

    if a.goals:
        tbl = Table(title="Goals", title_justify="left", header_style="bold cyan")
        for c in ("Goal", "Today", "Last 7", "Streak", "Best"):
            tbl.add_column(c, justify="right" if c != "Goal" else "left")
        for g in a.goals:
            today_v = (f"{g['today']:.0f}" if g["unit"] == "count" else fmt_dur(g["today"] * 60))
            ok = "green" if g["met"] and g["met"][-1] else "red"
            tbl.add_row(g["name"], f"[{ok}]{today_v}[/]", f"{g['last7']}/{min(7, len(g['met']))}",
                        str(g["streak"]), str(g["best"]))
        console.print(tbl)

    heat = a.heat
    if heat.values.sum() > 0:
        shades = " ░▒▓█"
        mx = heat.values.max()
        console.print("[bold]Distraction heatmap[/] (avg min/day; hours 0–23)")
        console.print("     " + "".join(f"{h:<3d}" if h % 3 == 0 else "   " for h in range(24)))
        for wd in WEEKDAYS:
            row = "".join(shades[min(4, int(v / mx * 4.999))] * 3 for v in heat.loc[wd])
            console.print(f"{wd}  [red]{row}[/]")

    if llm:
        from .insights.llm import summarize
        console.print(Panel(summarize(a), title="Local LLM summary", title_align="left", border_style="blue"))


# ---------------------------------------------------------------- export
@app.command()
def export(out: str, days: Annotated[int, typer.Option("--days", "-d")] = 30,
           afk: Annotated[bool, typer.Option("--afk", help="Include AFK/locked sessions")] = False):
    """Export sessions to CSV or JSON (chosen by the file extension)."""
    from pathlib import Path
    first, last = _period(days)
    df = data.load(_conn(), *data.period_bounds(first, last), include_afk=afk)
    df = df.assign(start=df["start"].astype(str), end=df["end"].astype(str), day=df["day"].astype(str))
    cols = ["start", "end", "dur", "device", "app_id", "label", "title", "site", "category", "score", "afk", "detail"]
    p = Path(out).expanduser()
    if p.suffix == ".json":
        df[cols].to_json(p, orient="records", indent=1, force_ascii=False)
    else:
        df[cols].to_csv(p, index=False)
    console.print(f"exported {len(df)} sessions ({first} – {last}) to {p}")


# ---------------------------------------------------------------- report
@app.command()
def report(days: Annotated[int, typer.Option("--days", "-d")] = 7,
           end: Annotated[str | None, typer.Option(help="Last day, YYYY-MM-DD (default today)")] = None,
           out: Annotated[str | None, typer.Option(help="Output directory")] = None,
           llm: Annotated[bool, typer.Option("--llm", help="Add a local Ollama summary")] = False,
           notify: Annotated[bool, typer.Option("--notify", help="Desktop notification when done")] = False):
    """Weekly markdown report with PNG charts, insights and suggestions."""
    import subprocess
    from pathlib import Path

    from .report import build
    last = date.fromisoformat(end) if end else data.today()
    path = build(_conn(), last, days, Path(out).expanduser() if out else None,
                 llm or bool(cfgmod.config().get("ollama", {}).get("enabled")))
    console.print(f"report: [bold]{path}[/]")
    if notify:
        subprocess.run(["notify-send", "-a", "timetrack", "Weekly report ready", str(path)], check=False)


# ---------------------------------------------------------------- dashboard
def dashboard_command(script, port: int, demo: bool) -> list[str]:
    """The streamlit command line. Static serving is on so the page can load the bundled JetBrains Mono;
    the theme is the phone app's (pure black, white accent) and is given here, not in a config.toml,
    because the service does not run from the repo."""
    import sys
    cmd = [sys.executable, "-m", "streamlit", "run", str(script),
           "--server.address", "127.0.0.1", "--server.port", str(port),
           "--server.headless", "true", "--server.enableStaticServing", "true",
           "--browser.gatherUsageStats", "false", "--client.toolbarMode", "viewer", "--theme.base", "dark",
           "--theme.backgroundColor", "#000000", "--theme.secondaryBackgroundColor", "#1a1a1c",
           "--theme.primaryColor", "#ffffff", "--theme.textColor", "#e9e9ea", "--theme.font", "monospace",
           "--theme.baseRadius", "none", "--theme.borderColor", "#2a2a2e"]
    if demo:
        cmd += ["--", "--demo"]
    return cmd


@app.command()
def dashboard(port: Annotated[int, typer.Option("--port")] = 8501,
              open_: Annotated[bool, typer.Option("--open", help="Open it in the browser")] = False):
    """Open the Streamlit dashboard (localhost only, Streamlit telemetry off)."""
    import socket
    import subprocess
    import sys
    from pathlib import Path
    url = f"http://127.0.0.1:{port}"
    with socket.socket() as sock:
        running = sock.connect_ex(("127.0.0.1", port)) == 0
    if running:                                   # already up (e.g. launched from the app menu before)
        if open_:
            subprocess.run(["xdg-open", url], check=False)
        console.print(f"dashboard already running: [bold]{url}[/]")
        return
    script = Path(__file__).parent / "dashboard" / "app.py"
    cmd = dashboard_command(script, port, _state["demo"])
    console.print(f"dashboard: [bold]{url}[/]  (Ctrl+C to stop)")
    proc = subprocess.Popen(cmd)
    if open_:
        for _ in range(100):                      # wait up to ~30 s for the server
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    subprocess.run(["xdg-open", url], check=False)
                    break
            time.sleep(0.3)
    proc.wait()


# ---------------------------------------------------------------- demo
@app.command("demo")
def demo_cmd(days: Annotated[int, typer.Option("--days")] = 30,
             seed: Annotated[int, typer.Option("--seed")] = 7):
    """Generate realistic fake data into a separate demo DB (use --demo with other commands)."""
    from .demo import write
    path, n_s, n_e = write(days=days, seed=seed)
    console.print(f"wrote {n_s} sessions and {n_e} phone events for {days} days to {path}\n"
                  "try: [bold]timetrack --demo insights[/], [bold]timetrack --demo dashboard[/]")


# ---------------------------------------------------------------- config
@config_app.command("init")
def config_init(force: Annotated[bool, typer.Option("--force")] = False):
    """Copy default config.yaml and categories.yaml to ~/.config/timetrack."""
    written = cfgmod.init_user_config(force)
    for p in written:
        console.print(f"wrote {p}")
    if not written:
        console.print(f"already present in {cfgmod.CONFIG_DIR} (use --force to overwrite)")


@config_app.command("path")
def config_path():
    """Show config and data locations."""
    console.print(f"config: {cfgmod.CONFIG_DIR}\ndata:   {cfgmod.DATA_DIR}")


def main() -> None:
    app()
