"""Blob encryption for the relay: 0x01 || nonce(12) || ChaCha20-Poly1305 ciphertext+tag."""

import base64
import gzip
import os
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

VERSION = b"\x01"
NONCE_LEN = 12
TAG_LEN = 16


class CryptoError(Exception):
    """A blob could not be opened."""


def aad(mailbox_id: str, channel: str, name: str | int) -> bytes:
    """Associated data that binds a blob to its slot on the relay."""
    return f"{mailbox_id}|{channel}|{name}".encode()


def seal(key: bytes, aad: bytes, plaintext: bytes, nonce: bytes | None = None) -> bytes:
    """Encrypt into a framed blob. Pass a nonce only for test vectors."""
    if nonce is None:
        nonce = os.urandom(NONCE_LEN)
    return VERSION + nonce + ChaCha20Poly1305(key).encrypt(nonce, plaintext, aad)


def open_blob(key: bytes, aad: bytes, blob: bytes) -> bytes:
    """Verify and decrypt a framed blob."""
    if len(blob) < len(VERSION) + NONCE_LEN + TAG_LEN:
        raise CryptoError(f"blob too short ({len(blob)} bytes)")
    if blob[:1] != VERSION:
        raise CryptoError(f"unknown blob version {blob[0]}")
    nonce, sealed = blob[1 : 1 + NONCE_LEN], blob[1 + NONCE_LEN :]
    try:
        return ChaCha20Poly1305(key).decrypt(nonce, sealed, aad)
    except InvalidTag as e:
        raise CryptoError("authentication failed (wrong key, wrong slot or tampered)") from e


def seal_gz(key: bytes, aad: bytes, data: bytes) -> bytes:
    """Gzip, then seal."""
    return seal(key, aad, gzip.compress(data))


def open_gz(key: bytes, aad: bytes, blob: bytes) -> bytes:
    """Open, then gunzip."""
    compressed = open_blob(key, aad, blob)
    try:
        return gzip.decompress(compressed)
    except (OSError, EOFError, zlib.error) as e:
        raise CryptoError(f"bad gzip payload: {e}") from e


def b64u(b: bytes) -> str:
    """base64url without padding."""
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    """Decode base64url without padding."""
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
