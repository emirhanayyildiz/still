"""Regenerate protocol/vectors.json: `uv run python protocol/gen_vectors.py`.

Keys and nonces are fixed so the output is reproducible. Never reuse them for real data.
"""

import json
from pathlib import Path

from timetrack.relay import crypto

MAILBOX = "00112233445566778899aabbccddeeff"
KEY = bytes(range(32))


def case(name: str, key: bytes, nonce: bytes, aad: bytes, plaintext: bytes,
         aad_field: str = "aad") -> dict:
    return {
        "name": name,
        "key_b64u": crypto.b64u(key),
        "nonce_hex": nonce.hex(),
        aad_field: aad.hex() if aad_field == "aad_hex" else aad.decode(),
        "plaintext_hex": plaintext.hex(),
        "blob_hex": crypto.seal(key, aad, plaintext, nonce).hex(),
    }


def build() -> dict:
    return {"cases": [
        # RFC 8439 section 2.8.2; its AAD is binary, hence aad_hex.
        case(
            "rfc8439-2.8.2",
            bytes(range(0x80, 0xA0)),
            bytes.fromhex("070000004041424344454647"),
            bytes.fromhex("50515253c0c1c2c3c4c5c6c7"),
            b"Ladies and Gentlemen of the class of '99: If I could offer you only one "
            b"tip for the future, sunscreen would be it.",
            aad_field="aad_hex",
        ),
        case("empty-plaintext", KEY, bytes([1]) * 12,
             crypto.aad(MAILBOX, "down", "ack"), b""),
        case("short-ascii", KEY, bytes([2]) * 12,
             crypto.aad(MAILBOX, "up", 1), b'{"through_seq": 1}'),
        case("binary-300", KEY, bytes([3]) * 12,
             crypto.aad(MAILBOX, "down", "snapshot"), bytes(i % 256 for i in range(300))),
    ]}


if __name__ == "__main__":
    out = Path(__file__).with_name("vectors.json")
    out.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"wrote {out}")
