"""Password hashing and token primitives."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings
from app.core.errors import UnauthorizedError

_hasher = PasswordHasher()
# Verified when an account does not exist, so response time does not reveal which emails are registered.
_DUMMY_HASH = _hasher.hash("documind-timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def create_access_token(user_id: uuid.UUID, token_version: int, login_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "sid": str(login_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> tuple[uuid.UUID, int, uuid.UUID | None]:
    """Return the user, their token version and the login. Tokens from before logins were named have none."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "ver", "type"]},
        )
        if payload["type"] != "access":
            raise UnauthorizedError("Invalid session. Log in again.")
        login_id = uuid.UUID(payload["sid"]) if "sid" in payload else None
        return uuid.UUID(payload["sub"]), int(payload["ver"]), login_id
    except (jwt.PyJWTError, ValueError) as exc:
        raise UnauthorizedError("Your session has expired. Log in again.") from exc


def new_opaque_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Tokens are high-entropy, so a fast hash is enough to make a leaked table useless."""
    return hashlib.sha256(token.encode()).hexdigest()
