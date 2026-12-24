"""Pretend to be the phone app: upload one encrypted batch (a 4-minute Instagram session) to the relay.

Uses the pairing in ~/.config/timetrack/relay.yaml. The next seq is one past the highest the
laptop has acked or the relay still holds, unless --seq is given.

    uv run python scripts/fake_phone.py [--seq N]
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from timetrack.relay import pairing
from timetrack.relay.client import RelayClient, RelayError
from timetrack.relay.crypto import CryptoError, aad, open_gz, seal_gz

IG = "package=com.instagram.android class=com.instagram.mainactivity.InstagramMainActivity"


def payload(now_ms: int) -> bytes:
    start = now_ms - 300_000
    lines = [f"time={start} type=SCREEN_INTERACTIVE package=android",
             f"time={start + 1_000} type=KEYGUARD_HIDDEN package=android",
             f"time={start + 2_000} type=ACTIVITY_RESUMED {IG}",
             f"time={start + 242_000} type=ACTIVITY_PAUSED {IG}"]
    head = {"v": 1, "device": "fake-phone", "now_ms": now_ms, "installed": {}}
    return (json.dumps(head) + "\n" + "\n".join(lines) + "\n").encode()


def next_seq(client: RelayClient, rc: pairing.RelayConfig) -> int:
    acked = 0
    blob, _ = client.get_down("ack")
    if blob:
        try:
            acked = json.loads(open_gz(rc.key, aad(rc.mailbox_id, "down", "ack"), blob))["through_seq"]
        except (CryptoError, ValueError, KeyError):
            pass
    pending, after = [], acked
    while True:
        items, more = client.list_up(after, 50)
        pending += [seq for seq, _ in items]
        if not items or not more:
            break
        after = items[-1][0]
    return max([acked, *pending]) + 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seq", type=int, help="upload under this seq instead of the next one")
    args = ap.parse_args()
    rc = pairing.load()
    if rc is None:
        print("not paired: run `uv run timetrack pair` first", file=sys.stderr)
        return 1
    client = RelayClient(rc.relay_url, rc.mailbox_id, rc.token)
    try:
        seq = args.seq or next_seq(client, rc)
        client.put_up(seq, seal_gz(rc.key, aad(rc.mailbox_id, "up", seq), payload(int(time.time() * 1000))))
    except RelayError as e:
        print(f"upload failed: {e}", file=sys.stderr)
        return 1
    print(f"uploaded seq {seq}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
