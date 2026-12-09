"""Shared JWT and password primitives."""
import hashlib
import os
import secrets


def session_secret() -> str:
    value = os.environ.get("SESSION_SECRET", "")
    if len(value.encode()) < 32:
        raise RuntimeError("SESSION_SECRET must have at least 32 bytes")
    return value


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"{salt}:{digest.hex()}"
