import base64

import httpx
import pytest

from timetrack.relay.client import RelayAuthError, RelayClient, RelayError

MAILBOX = "0123456789abcdef" * 2
TOKEN = "T" * 43
BASE = "https://relay.example"


def client(handler, base=BASE, token=TOKEN):
    return RelayClient(base, MAILBOX, token, http=httpx.Client(transport=httpx.MockTransport(handler)))


class Recorder:
    """Handler that answers every request the same way and remembers them."""

    def __init__(self, status=200, **kwargs):
        self.requests = []
        self.status, self.kwargs = status, kwargs

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, **self.kwargs)

    def seen(self):
        r = self.requests[-1]
        return r.method, str(r.url), r.headers.get("Authorization")


def test_list_up_decodes_base64_and_more():
    items = [{"seq": 3, "data": base64.b64encode(b"\x01abc").decode()},
             {"seq": 4, "data": base64.b64encode(b"\x00\xff").decode()}]
    rec = Recorder(json={"items": items, "more": True})
    assert client(rec).list_up(2) == ([(3, b"\x01abc"), (4, b"\x00\xff")], True)
    assert rec.seen() == ("GET", f"{BASE}/v1/m/{MAILBOX}/up?after=2&limit=10", f"Bearer {TOKEN}")


@pytest.mark.parametrize("body", [
    b"<html>", b"[]", b'{"items": []}', b'{"items": [{"seq": 1}], "more": false}',
    b'{"items": [{"seq": "1", "data": ""}], "more": false}',
    b'{"items": [{"seq": 1, "data": "!!"}], "more": false}',
])
def test_list_up_malformed_body_raises_relay_error(body):
    with pytest.raises(RelayError):
        client(Recorder(content=body)).list_up(0)


def test_enroll_posts_with_enroll_key_and_returns_token():
    rec = Recorder(201, json={"token": "fresh"})
    assert client(rec, base=BASE + "/", token="").enroll("enroll-secret", MAILBOX) == "fresh"
    assert rec.seen() == ("POST", f"{BASE}/v1/mailboxes", "Bearer enroll-secret")
    assert rec.requests[0].read().replace(b" ", b"") == b'{"mailbox_id":"%s"}' % MAILBOX.encode()


@pytest.mark.parametrize("body", [b"nope", b"{}", b'{"token": 5}', b'{"token": ""}'])
def test_enroll_without_a_token_raises_relay_error(body):
    with pytest.raises(RelayError):
        client(Recorder(201, content=body)).enroll("k", MAILBOX)


def test_delete_and_refresh_use_documented_routes():
    rec = Recorder(204)
    c = client(rec)
    c.delete_mailbox()
    assert rec.seen()[:2] == ("DELETE", f"{BASE}/v1/m/{MAILBOX}")
    c.delete_up(7)
    assert rec.seen()[:2] == ("DELETE", f"{BASE}/v1/m/{MAILBOX}/up/7")
    refresh = Recorder(202)
    client(refresh).refresh()
    assert refresh.seen()[:2] == ("POST", f"{BASE}/v1/m/{MAILBOX}/refresh")


@pytest.mark.parametrize("status", [201, 200])
def test_put_up_accepts_new_and_repeated_seq(status):
    rec = Recorder(status)
    client(rec).put_up(8, b"blob")
    assert rec.seen()[:2] == ("PUT", f"{BASE}/v1/m/{MAILBOX}/up/8")
    assert rec.requests[0].read() == b"blob"


def test_put_down_returns_etag():
    rec = Recorder(200, headers={"ETag": '"abc"'})
    assert client(rec).put_down("ack", b"blob") == '"abc"'
    assert rec.seen()[:2] == ("PUT", f"{BASE}/v1/m/{MAILBOX}/down/ack")


def test_get_down_returns_blob_and_etag():
    rec = Recorder(200, content=b"blob", headers={"ETag": '"abc"'})
    assert client(rec).get_down("snapshot") == (b"blob", '"abc"')
    assert "If-None-Match" not in rec.requests[0].headers


def test_get_down_304_returns_none():
    rec = Recorder(304)
    assert client(rec).get_down("snapshot", '"abc"') == (None, '"abc"')
    assert rec.requests[0].headers["If-None-Match"] == '"abc"'


def test_get_down_never_written_returns_none():
    assert client(Recorder(404)).get_down("ack") == (None, None)


def test_401_raises_auth_error():
    with pytest.raises(RelayAuthError) as e:
        client(Recorder(401)).list_up(0)
    assert e.value.status == 401
    assert TOKEN not in str(e.value)


@pytest.mark.parametrize("status", [302, 404, 409, 413, 429, 500, 503])
def test_unexpected_status_raises_relay_error(status):
    with pytest.raises(RelayError) as e:
        client(Recorder(status)).put_up(1, b"x")
    assert type(e.value) is RelayError
    assert e.value.status == status


def test_connect_error_raises_relay_error():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(RelayError) as e:
        client(refuse).list_up(0)
    assert e.value.status is None
    assert "ConnectError" in str(e.value)


@pytest.mark.parametrize("token", ["hidden\nvalue", "hiddén-value"])
def test_unsendable_token_raises_relay_error_without_leaking_it(token):
    # A real transport: it is the layer that rejects the header (nothing listens on port 9).
    c = RelayClient("http://127.0.0.1:9", MAILBOX, token)
    with pytest.raises(RelayError) as e:
        c.delete_up(1)
    assert "hidd" not in str(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_invalid_url_raises_relay_error():
    with pytest.raises(RelayError):
        RelayClient("http://[bad", MAILBOX, TOKEN).refresh()


@pytest.mark.parametrize("base, expected", [
    ("https://relay.example/", "wss://relay.example"),
    ("http://localhost:8787", "ws://localhost:8787"),
])
def test_ws_url_uses_wss(base, expected):
    assert RelayClient(base, MAILBOX, TOKEN).ws_url() == f"{expected}/v1/m/{MAILBOX}/ws"


def test_command_routes():
    rec = Recorder(json={"items": [{"seq": 9, "data": base64.b64encode(b"\x01c").decode()}]})
    assert client(rec).list_cmd(4) == [(9, b"\x01c")]
    assert rec.seen()[:2] == ("GET", f"{BASE}/v1/m/{MAILBOX}/cmd?after=4")
    rec = Recorder(204)
    client(rec).delete_cmd(9)
    assert rec.seen()[:2] == ("DELETE", f"{BASE}/v1/m/{MAILBOX}/cmd/9")
    rec = Recorder(201, json={"listeners": 1})
    assert client(rec).put_cmd(9, b"x") == 1


def test_list_cmd_on_a_relay_without_commands_is_empty():
    assert client(Recorder(404)).list_cmd(0) == []
