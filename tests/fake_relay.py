"""An in-memory stand-in for RelayClient (same methods, dicts instead of HTTP)."""

from __future__ import annotations

from timetrack.relay.client import RelayError


class FakeRelay:
    def __init__(self, mailbox_id: str = "ab" * 16, page_size: int = 10):
        self.mailbox_id = mailbox_id
        self.base_url = "http://127.0.0.1:1"
        self.page_size = page_size
        self.up: dict[int, bytes] = {}
        self.down: dict[str, bytes] = {}
        self.etags: dict[str, str] = {}
        self.refreshes = 0
        self.fail_on_delete_seq: int | None = None
        self.fail_on_list = False
        self.fail_on_put_down = False
        self.deleted = False
        self.cmd: dict[int, bytes] = {}

    def enroll(self, enroll_key: str, mailbox_id: str) -> str:
        self.mailbox_id = mailbox_id
        return "T" * 43

    def delete_mailbox(self) -> None:
        self.deleted = True
        self.up.clear()
        self.down.clear()

    def list_up(self, after: int, limit: int = 10) -> tuple[list[tuple[int, bytes]], bool]:
        if self.fail_on_list:
            raise RelayError("GET up: relay request failed (fake)")
        seqs = sorted(s for s in self.up if s > after)
        page = seqs[: min(limit, self.page_size)]
        return [(s, self.up[s]) for s in page], len(seqs) > len(page)

    def delete_up(self, seq: int) -> None:
        if seq == self.fail_on_delete_seq:
            raise RelayError(f"DELETE up/{seq}: relay request failed (fake)")
        self.up.pop(seq, None)

    def put_up(self, seq: int, blob: bytes) -> None:
        self.up.setdefault(seq, blob)

    def put_down(self, name: str, blob: bytes) -> str:
        if self.fail_on_put_down:
            raise RelayError(f"PUT down/{name}: relay request failed (fake)")
        self.down[name] = blob
        self.etags[name] = f'"{len(self.etags) + 1}"'
        return self.etags[name]

    def get_down(self, name: str, etag: str | None = None) -> tuple[bytes | None, str | None]:
        if name not in self.down or self.etags[name] == etag:
            return None, etag
        return self.down[name], self.etags[name]

    def list_cmd(self, after: int = 0) -> list[tuple[int, bytes]]:
        return [(s, self.cmd[s]) for s in sorted(self.cmd) if s > after]

    def delete_cmd(self, seq: int) -> None:
        self.cmd.pop(seq, None)

    def put_cmd(self, seq: int, blob: bytes) -> int:
        self.cmd.setdefault(seq, blob)
        return 0

    def ws_url(self) -> str:
        return self.base_url.replace("http", "ws", 1) + f"/v1/m/{self.mailbox_id}/ws"

    def refresh(self) -> None:
        self.refreshes += 1

    def close(self) -> None:
        pass
