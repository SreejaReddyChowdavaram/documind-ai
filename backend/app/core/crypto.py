"""Encryption of small secrets in the database, and time-based one-time codes (RFC 6238)."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError

PERIOD = 30
DIGITS = 6
# Codes from the step before and after are accepted, because phone clocks drift.
DRIFT = 1
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no characters that look alike


def _key(purpose: bytes) -> bytes:
    settings = get_settings()
    material = (settings.encryption_key or settings.jwt_secret).encode()
    return HKDF(SHA256(), 32, salt=None, info=b"documind:" + purpose).derive(material)


def encrypt(value: str) -> str:
    return Fernet(base64.urlsafe_b64encode(_key(b"totp"))).encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return Fernet(base64.urlsafe_b64encode(_key(b"totp"))).decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ServiceUnavailableError(
            "Two-factor codes cannot be checked because the server's encryption key changed. "
            "Contact the administrator."
        ) from exc


def hash_recovery_code(code: str) -> str:
    """Keyed, because a code is short enough to guess from a plain hash if the table leaked."""
    normal = "".join(ch for ch in code.lower() if ch.isalnum())
    return hmac.new(_key(b"recovery"), normal.encode(), hashlib.sha256).hexdigest()


def new_recovery_code() -> str:
    text = "".join(secrets.choice(_ALPHABET) for _ in range(12))
    return f"{text[:4]}-{text[4:8]}-{text[8:]}"


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_uri(secret: str, account: str) -> str:
    """What authenticator apps read from a QR code."""
    return f"otpauth://totp/DocuMind%20AI:{quote(account)}?secret={secret}&issuer=DocuMind%20AI"


def totp_code(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_step(secret: str, code: str, last_step: int | None) -> int | None:
    """Return the time step a code belongs to, or None. A step at or before `last_step` was already used."""
    now = int(time.time()) // PERIOD
    found = None
    for step in range(now - DRIFT, now + DRIFT + 1):
        if hmac.compare_digest(totp_code(secret, step), code) and (last_step is None or step > last_step):
            found = step
    return found
