"""The phone app's Kotlin engine and the laptop agree on the upload format.

SyncEngineTest.writesInteropUploadForPython (run with `./gradlew :app:testDebugUnitTest` in
app/android) leaves a real sealed upload in app/build/interop/upload.json; this opens it with
the laptop's crypto and ingests it. Skipped when the Kotlin tests have not been run.
"""

import json
from pathlib import Path

import pytest

from timetrack import db
from timetrack.phone.ingest import ingest_text
from timetrack.relay.crypto import aad, open_gz, unb64u

UPLOAD = Path(__file__).resolve().parent.parent / "app" / "build" / "interop" / "upload.json"

pytestmark = pytest.mark.skipif(not UPLOAD.exists(), reason="run the app's Kotlin unit tests first")


def test_kotlin_upload_opens_and_ingests(tmp_path):
    up = json.loads(UPLOAD.read_text())
    text = open_gz(unb64u(up["key_b64u"]), aad(up["mailbox_id"], "up", up["seq"]), unb64u(up["blob_b64u"])).decode()
    header, *lines = text.rstrip("\n").split("\n")
    assert lines == up["lines"]
    h = json.loads(header)
    assert h["v"] == 1 and type(h["now_ms"]) is int
    assert h["installed"] == {"com.instagram.android": 1_700_000_000_000, "com.reddit.frontpage": None}

    conn = db.connect(tmp_path / "t.db")
    result = ingest_text(conn, text)
    assert result.events == 2
    assert result.new == 1
    rows = conn.execute("SELECT COUNT(*) FROM phone_events").fetchone()[0]
    assert rows >= 1
