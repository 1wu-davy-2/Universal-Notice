"""Token / password / ULID helpers (stdlib only, no third-party dependencies)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import string
import threading
import time

SESSION_TOKEN_PREFIX = "un_"
SOURCE_TOKEN_PREFIX = "uns_"
API_KEY_PREFIX = "unk_"
TOKEN_PREFIX_LENGTH = 10

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 200_000
PBKDF2_SALT_BYTES = 16
PBKDF2_DKLEN = 32

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_RAND_BITS = 80
_ULID_MAX_RAND = (1 << _ULID_RAND_BITS) - 1
_ulid_lock = threading.Lock()
_ulid_last_ms = -1
_ulid_last_rand = 0


# --------------------------------------------------------------------------- tokens


def _random_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def generate_session_token() -> str:
    """``un_`` + 43 URL-safe characters."""
    return _random_token(SESSION_TOKEN_PREFIX)


def generate_source_token() -> str:
    """``uns_`` + 43 URL-safe characters."""
    return _random_token(SOURCE_TOKEN_PREFIX)


def generate_api_key() -> str:
    """``unk_`` + 43 URL-safe characters (long-lived push API key)."""
    return _random_token(API_KEY_PREFIX)


def hash_token(token: str) -> str:
    """SHA-256 hex digest of a token; only this value is ever stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_prefix(token: str) -> str:
    """First 10 characters of a token, for display only."""
    return token[:TOKEN_PREFIX_LENGTH]


# --------------------------------------------------------------------------- passwords


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Return ``pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>``."""
    salt = os.urandom(PBKDF2_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=PBKDF2_DKLEN)
    return f"{PBKDF2_ALGORITHM}${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification against a stored PBKDF2 hash string."""
    try:
        algorithm, iterations_raw, salt_b64, hash_b64 = stored.split("$", 3)
        if algorithm != PBKDF2_ALGORITHM:
            return False
        iterations = int(iterations_raw)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
    except (ValueError, TypeError):
        return False
    if iterations <= 0 or not salt or not expected:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=len(expected))
    return hmac.compare_digest(digest, expected)


def generate_pairing_code() -> str:
    """6-digit numeric pairing code (leading zeros preserved)."""
    return f"{secrets.randbelow(1_000_000):06d}"


_ADMIN_PASSWORD_ALPHABET = string.ascii_letters + string.digits


def generate_admin_password(length: int = 16) -> str:
    return "".join(secrets.choice(_ADMIN_PASSWORD_ALPHABET) for _ in range(length))


# --------------------------------------------------------------------------- ULID


def _encode_crockford(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ULID_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid() -> str:
    """Generate a 26-character ULID: 48-bit millisecond timestamp + 80-bit randomness.

    Generators within the same millisecond are monotonically increasing
    (the random component is incremented instead of re-rolled).
    """
    global _ulid_last_ms, _ulid_last_rand
    with _ulid_lock:
        now_ms = time.time_ns() // 1_000_000
        if now_ms <= _ulid_last_ms:
            now_ms = _ulid_last_ms
            rand = _ulid_last_rand + 1
            if rand > _ULID_MAX_RAND:
                now_ms += 1
                rand = secrets.randbits(_ULID_RAND_BITS)
        else:
            rand = secrets.randbits(_ULID_RAND_BITS)
        _ulid_last_ms = now_ms
        _ulid_last_rand = rand
    return _encode_crockford(now_ms, 10) + _encode_crockford(rand, 16)
