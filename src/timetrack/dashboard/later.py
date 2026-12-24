"""The dashboard's "Later" tab: items saved for later (mostly from the phone)."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime

from timetrack import db
from timetrack.insights import data
from timetrack.relay.remote import _LINK


@dataclass
class Item:
    id: int
    text: str
    added: str
    link: str | None        # set only for a plain http(s) link, the only kind made clickable


def items(conn: sqlite3.Connection) -> list[Item]:
    out = []
    for r in db.later_waiting(conn):
        text = r["text"].strip()
        out.append(Item(r["id"], r["text"], datetime.fromtimestamp(r["added_at"], data.local_tz())
                        .strftime("%a %d %b %H:%M"), text if _LINK.fullmatch(text) else None))
    return out


def render(st, conn: sqlite3.Connection) -> None:
    """Draw the list; the text is never rendered as markdown or HTML."""
    rows = items(conn)
    st.caption(f"{len(rows)} waiting · save from the phone's share sheet, or `timetrack later` in a terminal")
    if not rows:
        st.info("Nothing saved for later.")
    for it in rows:
        with st.container(border=True):
            c1, c2, c3 = st.columns([8, 1, 1])
            c1.caption(it.added)
            c1.text(it.text if len(it.text) <= 2000 else it.text[:2000] + "…")
            if it.link:
                c2.link_button("Open", it.link)
            if c3.button("Done", key=f"later_done_{it.id}"):
                db.later_done(conn, it.id, time.time())
                st.rerun()
