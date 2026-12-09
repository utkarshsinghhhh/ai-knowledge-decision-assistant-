from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from .config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# --- sessions ---------------------------------------------------------------

def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def session_row_id(cookie_value: str) -> str:
    return sha256_hex(cookie_value)


def session_expiry(days: int | None = None) -> str:
    delta = timedelta(days=days or settings.session_days)
    return (datetime.now(timezone.utc) + delta).replace(microsecond=0).isoformat()


# --- assistant tokens -------------------------------------------------------

def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.app_secret.encode()).digest())
    return Fernet(key)


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:  # pragma: no cover - misconfiguration
        raise RuntimeError("Cannot decrypt assistant token; check APP_SECRET") from exc


def new_assistant_token() -> dict[str, str]:
    token = secrets.token_urlsafe(32)
    return {
        "token": token,
        "hash": sha256_hex(token),
        "enc": encrypt_token(token),
        "prefix": token[:8],
    }
