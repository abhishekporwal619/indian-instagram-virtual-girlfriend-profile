"""Encryption at rest for Graph API tokens (ARCHITECTURE section 4.2 AccountCredential)."""

from __future__ import annotations

import os

from cryptography.fernet import Fernet

from ..config import get_settings


def _key_path():
    return get_settings().token_key_path


def get_key() -> bytes:
    path = _key_path()
    if path.exists():
        return path.read_bytes().strip()
    key = Fernet.generate_key()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(key)
    try:
        os.chmod(path, 0o600)
    except Exception:  # pragma: no cover (Windows)
        pass
    return key


def encrypt(plaintext: str) -> bytes:
    return Fernet(get_key()).encrypt(plaintext.encode("utf-8"))


def decrypt(ciphertext: bytes) -> str:
    return Fernet(get_key()).decrypt(ciphertext).decode("utf-8")
