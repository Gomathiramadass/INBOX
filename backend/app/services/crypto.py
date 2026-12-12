"""Fernet token encryption helpers."""
from __future__ import annotations

import os
from cryptography.fernet import Fernet, InvalidToken

_key: bytes | None = None


def _get_key() -> bytes:
    global _key
    if _key is None:
        raw = os.environ.get("TOKEN_ENCRYPTION_KEY", "")
        if not raw:
            raise RuntimeError(
                "TOKEN_ENCRYPTION_KEY env var is not set. "
                "Generate one: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        _key = raw.encode() if isinstance(raw, str) else raw
    return _key


def encrypt_token(plaintext: str) -> str:
    f = Fernet(_get_key())
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str) -> str:
    f = Fernet(_get_key())
    try:
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid or corrupted encrypted token") from exc
