import gzip
import json
from pathlib import Path

import pytest

from timetrack.relay import crypto

KEY = bytes(range(32))
MAILBOX = "00112233445566778899aabbccddeeff"
AAD = crypto.aad(MAILBOX, "up", 1)
VECTORS = Path(__file__).parent.parent / "protocol" / "vectors.json"

# RFC 8439 section 2.8.2, typed here so the known answer does not depend on our generator.
RFC_PLAINTEXT = (
    b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip "
    b"for the future, sunscreen would be it."
)
RFC_KEY = bytes(range(0x80, 0xA0))
RFC_NONCE = bytes.fromhex("070000004041424344454647")
RFC_AAD = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
RFC_CIPHERTEXT = bytes.fromhex(
    "d31a8d34648e60db7b86afbc53ef7ec2a4aded51296e08fea9e2b5a736ee62d6"
    "3dbea45e8ca9671282fafb69da92728b1a71de0a9e060b2905d6a5b67ecd3b36"
    "92ddbd7f2d778b8c9803aee328091b58fab324e4fad675945585808b4831d7bc"
    "3ff4def08e4b7a9de576d26586cec64b6116"
)
RFC_TAG = bytes.fromhex("1ae10b594f09e26a7e902ecbd0600691")


def load_cases():
    return {c["name"]: c for c in json.loads(VECTORS.read_text())["cases"]}


def case_aad(case):
    return bytes.fromhex(case["aad_hex"]) if "aad_hex" in case else case["aad"].encode()


def test_aad_format():
    assert crypto.aad(MAILBOX, "up", 7) == f"{MAILBOX}|up|7".encode()
    assert crypto.aad(MAILBOX, "down", "ack") == f"{MAILBOX}|down|ack".encode()


def test_seal_frames_version_nonce_ciphertext_tag():
    nonce = bytes(range(12))
    blob = crypto.seal(KEY, AAD, b"hello", nonce)
    assert blob[:1] == b"\x01"
    assert blob[1:13] == nonce
    assert len(blob) == 1 + 12 + 5 + 16
    assert crypto.open_blob(KEY, AAD, blob) == b"hello"


def test_wrong_aad_rejected():
    blob = crypto.seal(KEY, crypto.aad(MAILBOX, "up", 1), b"data")
    with pytest.raises(crypto.CryptoError):
        crypto.open_blob(KEY, crypto.aad(MAILBOX, "up", 2), blob)


def test_tampered_blob_rejected():
    blob = crypto.seal(KEY, AAD, b"data")
    bad = [
        blob[:-1] + bytes([blob[-1] ^ 1]),
        b"\x02" + blob[1:],
        blob[:10],
        b"",
    ]
    for tampered in bad:
        with pytest.raises(crypto.CryptoError):
            crypto.open_blob(KEY, AAD, tampered)


def test_random_nonce_differs():
    assert crypto.seal(KEY, AAD, b"same") != crypto.seal(KEY, AAD, b"same")


def test_gz_roundtrip():
    blob = crypto.seal_gz(KEY, AAD, b"x" * 10000)
    assert len(blob) < 200
    assert crypto.open_gz(KEY, AAD, blob) == b"x" * 10000


@pytest.mark.parametrize(
    "plaintext",
    [
        b"not gzip at all",
        gzip.compress(b"x" * 100)[:-4],  # truncated stream
        gzip.compress(b"x" * 100)[:10] + b"\xff" * 12,  # corrupt deflate data
    ],
    ids=["not-gzip", "truncated", "corrupt"],
)
def test_open_gz_rejects_bad_gzip(plaintext):
    blob = crypto.seal(KEY, AAD, plaintext)
    with pytest.raises(crypto.CryptoError):
        crypto.open_gz(KEY, AAD, blob)


def test_b64u_is_unpadded_base64url():
    assert crypto.b64u(b"\xfb\xff") == "-_8"
    for n in range(5):
        data = bytes([0xFB] * n)
        assert "=" not in crypto.b64u(data)
        assert crypto.unb64u(crypto.b64u(data)) == data


def test_rfc8439_known_answer():
    framed = b"\x01" + RFC_NONCE + RFC_CIPHERTEXT + RFC_TAG
    assert crypto.seal(RFC_KEY, RFC_AAD, RFC_PLAINTEXT, RFC_NONCE) == framed
    assert crypto.open_blob(RFC_KEY, RFC_AAD, framed) == RFC_PLAINTEXT


def test_vectors_include_the_rfc_example():
    case = load_cases()["rfc8439-2.8.2"]
    assert "aad" not in case
    assert crypto.unb64u(case["key_b64u"]) == RFC_KEY
    assert bytes.fromhex(case["nonce_hex"]) == RFC_NONCE
    assert bytes.fromhex(case["aad_hex"]) == RFC_AAD
    assert bytes.fromhex(case["plaintext_hex"]) == RFC_PLAINTEXT
    assert bytes.fromhex(case["blob_hex"]) == b"\x01" + RFC_NONCE + RFC_CIPHERTEXT + RFC_TAG


def test_vectors_match():
    for name, case in load_cases().items():
        key = crypto.unb64u(case["key_b64u"])
        nonce = bytes.fromhex(case["nonce_hex"])
        plaintext = bytes.fromhex(case["plaintext_hex"])
        blob = bytes.fromhex(case["blob_hex"])
        assert crypto.seal(key, case_aad(case), plaintext, nonce) == blob, name
        assert crypto.open_blob(key, case_aad(case), blob) == plaintext, name


def test_vectors_cover_required_shapes():
    cases = load_cases()
    assert cases["empty-plaintext"]["plaintext_hex"] == ""
    assert bytes.fromhex(cases["short-ascii"]["plaintext_hex"]).isascii()
    assert len(bytes.fromhex(cases["binary-300"]["plaintext_hex"])) == 300
    for name in ("empty-plaintext", "short-ascii", "binary-300"):
        assert "aad_hex" not in cases[name]
        assert cases[name]["aad"].startswith(f"{MAILBOX}|")
