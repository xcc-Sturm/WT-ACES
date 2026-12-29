"""Password hashing and opaque bearer tokens."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

PBKDF2_ROUNDS = 120_000
TOKEN_TTL_SECONDS = 7 * 24 * 3600


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ROUNDS
    )
    return digest.hex(), salt


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    actual, _ = hash_password(password, salt)
    return hmac.compare_digest(actual, expected_hash)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_expiry(now: int | None = None) -> int:
    return (now if now is not None else int(time.time())) + TOKEN_TTL_SECONDS
