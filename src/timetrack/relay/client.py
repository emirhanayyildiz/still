"""HTTP client for the relay (API in protocol/README.md).

Every failure comes out as a RelayError. Messages carry the method, path and status only, never
headers or bodies, and the underlying exception is not chained: it can quote a header.
"""

from __future__ import annotations

import base64

import httpx

TIMEOUT_S = 30.0                       # a full page of blobs is about 11 MB of JSON


class RelayError(Exception):
    """The relay could not be reached or did not answer as expected. Worth retrying."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class RelayAuthError(RelayError):
    """401: the token or enroll key was refused."""


class RelayClient:
    def __init__(self, base_url: str, mailbox_id: str = "", token: str = "",
                 http: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        self.mailbox_id = mailbox_id
        self.token = token
        self.http = http or httpx.Client(timeout=TIMEOUT_S)

    def enroll(self, enroll_key: str, mailbox_id: str) -> str:
        """Create a mailbox and return its access token."""
        r = self._request("POST", "/v1/mailboxes", ok=(201,), bearer=enroll_key,
                          json={"mailbox_id": mailbox_id})
        try:
            token = r.json()["token"]
        except (ValueError, KeyError, TypeError):
            token = None
        if not isinstance(token, str) or not token:
            raise RelayError("relay sent no token on enrolment", r.status_code)
        return token

    def delete_mailbox(self) -> None:
        self._request("DELETE", self._path(), ok=(204,))

    def list_up(self, after: int, limit: int = 10) -> tuple[list[tuple[int, bytes]], bool]:
        """Pending uploads with seq > after, oldest first, and whether more are waiting.

        A page may hold fewer than `limit` items even when more are waiting.
        """
        r = self._request("GET", self._path("/up"), ok=(200,), params={"after": after, "limit": limit})
        try:
            body = r.json()
            items = [(item["seq"], base64.b64decode(item["data"], validate=True)) for item in body["items"]]
            more = body["more"]
            if not isinstance(more, bool) or any(type(seq) is not int for seq, _ in items):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise RelayError("relay sent a malformed upload list", r.status_code) from None
        return items, more

    def delete_up(self, seq: int) -> None:
        self._request("DELETE", self._path(f"/up/{seq}"), ok=(204,))

    def put_up(self, seq: int, blob: bytes) -> None:
        self._request("PUT", self._path(f"/up/{seq}"), ok=(200, 201), content=blob)

    def list_cmd(self, after: int = 0) -> list[tuple[int, bytes]]:
        """Commands from the phone with seq > after, oldest first; [] from a relay that has none."""
        r = self._request("GET", self._path("/cmd"), ok=(200, 404), params={"after": after})
        if r.status_code == 404:
            return []
        try:
            items = [(item["seq"], base64.b64decode(item["data"], validate=True)) for item in r.json()["items"]]
            if any(type(seq) is not int for seq, _ in items):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise RelayError("relay sent a malformed command list", r.status_code) from None
        return items

    def delete_cmd(self, seq: int) -> None:
        self._request("DELETE", self._path(f"/cmd/{seq}"), ok=(204,))

    def put_cmd(self, seq: int, blob: bytes) -> int:
        """Send a command; returns how many laptops were listening."""
        r = self._request("PUT", self._path(f"/cmd/{seq}"), ok=(200, 201), content=blob)
        try:
            return int(r.json().get("listeners", 0)) if r.status_code == 201 else 0
        except (ValueError, AttributeError):
            return 0

    def put_down(self, name: str, blob: bytes) -> str:
        """Store `ack` or `snapshot`; returns its ETag."""
        r = self._request("PUT", self._path(f"/down/{name}"), ok=(200,), content=blob)
        etag = r.headers.get("ETag")
        if not etag:
            raise RelayError("relay sent no ETag", r.status_code)
        return etag

    def get_down(self, name: str, etag: str | None = None) -> tuple[bytes | None, str | None]:
        """(blob, etag), or (None, the etag passed in) if unchanged or never written."""
        headers = {"If-None-Match": etag} if etag else {}
        r = self._request("GET", self._path(f"/down/{name}"), ok=(200, 304, 404), headers=headers)
        if r.status_code != 200:
            return None, etag
        return r.content, r.headers.get("ETag")

    def ws_url(self) -> str:
        scheme, sep, rest = self.base_url.partition("://")
        scheme = {"https": "wss", "http": "ws"}.get(scheme, scheme)
        return f"{scheme}{sep}{rest}{self._path('/ws')}"

    def refresh(self) -> None:
        self._request("POST", self._path("/refresh"), ok=(202,))

    def close(self) -> None:
        self.http.close()

    def _path(self, suffix: str = "") -> str:
        return f"/v1/m/{self.mailbox_id}{suffix}"

    def _request(self, method: str, path: str, *, ok: tuple[int, ...], bearer: str | None = None,
                 headers: dict[str, str] | None = None, **kwargs) -> httpx.Response:
        auth = {"Authorization": f"Bearer {self.token if bearer is None else bearer}"}
        try:
            r = self.http.request(method, self.base_url + path, headers=auth | (headers or {}), **kwargs)
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as e:
            raise RelayError(f"{method} {path}: relay request failed ({type(e).__name__})") from None
        if r.status_code in ok:
            return r
        error = RelayAuthError if r.status_code == 401 else RelayError
        raise error(f"{method} {path}: relay answered {r.status_code}", r.status_code)
