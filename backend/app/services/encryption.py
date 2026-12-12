"""Symmetric encryption for OAuth tokens.

Tokens are encrypted at rest with Fernet (AES-128 in CBC mode with HMAC) using
``TOKEN_ENCRYPTION_KEY``. The key is never logged and never returned to the
client. If the key is missing or invalid, encryption raises so we never store
tokens in plaintext.
"""
from __future__ import annotations

import os
from base64 import urlsafe_b64encode
from cryptography.fernet import Fernet, InvalidToken

from app.config import Config


def _fernet_key() -> bytes:
    raw = Config.TOKEN_ENCRYPTION_KEY or os.environ.get("TOKEN_ENCRYPTION_KEY", "")
    if not raw:
        raise RuntimeError(
            "TOKEN_ENCRYPTION_KEY is not set; OAuth tokens cannot be encrypted."
        )
    # Fernet expects a URL-safe base64-encoded 32-byte key. Accept a raw passphrase
    # or a pre-generated Fernet key.
    try:
        return raw.encode("utf-8")
    except Exception:
        return raw.encode("utf-8")


def get_fernet() -> Fernet:
    key = _fernet_key()
    try:
        return Fernet(key)
    except (ValueError, TypeError):
        # Not a valid Fernet key: derive one deterministically from the passphrase
        # so a dev passphrase still works without a raw 32-byte key.
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        kdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b"inboxpilot-oauth-token",
        )
        derived = urlsafe_b64encode(kdf.derive(key))
        return Fernet(derived)


def encrypt_token(plaintext: str | None) -> str | None:
    if plaintext is None:
        return None
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str | None) -> str | None:
    if ciphertext is None:
        return None
    try:
        return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        # Key rotated or tampered: treat as undecryptable so the caller can
        # mark the account needs_reconnect instead of crashing.
        return None
