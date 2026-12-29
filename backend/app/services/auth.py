"""Accounts, login sessions, email verification, password reset and two-factor login."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import crypto, security
from app.core.config import get_settings
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
    ValidationFailedError,
)
from app.db.base import utcnow
from app.db.models import (
    ApiToken,
    Document,
    EmailedToken,
    EmailVerificationToken,
    PasswordResetToken,
    RecoveryCode,
    RefreshToken,
    User,
)
from app.services import mail
from app.services.files import remove_files
from app.services.jobs import enqueue
from app.worker import tasks

logger = logging.getLogger(__name__)
# Two browser tabs may refresh at the same moment. Reuse within this window is not treated as theft.
REUSE_GRACE = timedelta(seconds=30)
API_TOKEN_PREFIX = "dm_"  # noqa: S105
RECOVERY_CODES = 10


@dataclass
class Login:
    """One device's login. `id` stays the same while its refresh token is replaced again and again."""

    id: uuid.UUID
    user: User
    refresh_token: str


# --- Registration and email verification ------------------------------------------------------


def register(session: Session, name: str, email: str, password: str) -> User | None:
    """Create an account. Returns None when the person must confirm their address before logging in.

    In that case a known address gets the same reply as a new one, and its owner is told by email.
    """
    must_verify = get_settings().require_email_verification
    user = User(name=name, email=email.lower(), password_hash=security.hash_password(password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if not must_verify:
            raise ConflictError(
                "An account with this email already exists. Log in instead.", code="email_taken"
            ) from exc
    if must_verify:
        _queue_email("register", email)
        return None
    if mail.available():
        # Not required here, so a queue problem must not undo a registration that already worked.
        enqueue(tasks.send_account_email, "verify", user.email)
    return user


def _queue_email(kind: mail.Kind, email: str) -> None:
    """Queued for unknown addresses too: the reply and its timing must not depend on the account."""
    if not enqueue(tasks.send_account_email, kind, email.lower()):
        raise ServiceUnavailableError("Email can't be sent right now. Try again in a few minutes.")


def resend_verification(email: str) -> None:
    if not mail.available():
        raise ServiceUnavailableError("Email is not set up on this server. Contact the administrator.")
    _queue_email("verify", email)


def verify_email(session: Session, token: str) -> None:
    user = _spend(session, EmailVerificationToken, token, "confirmation")
    user.email_verified_at = user.email_verified_at or utcnow()


def _spend(session: Session, model: type[EmailedToken], token: str, what: str) -> User:
    """Use up an emailed token. The row lock lets only one of two simultaneous requests have it."""
    query = select(model).where(model.token_hash == security.hash_token(token)).with_for_update()
    row: EmailedToken | None = session.scalar(query)
    if row is None or row.expires_at <= utcnow():
        raise ValidationFailedError(
            f"This {what} link is invalid or has expired. Request a new one.", code="invalid_link"
        )
    session.delete(row)
    return session.get_one(User, row.user_id)


def _check_verified(user: User) -> None:
    if get_settings().require_email_verification and not user.email_verified:
        raise ForbiddenError(
            "Confirm your email address first. Open the link we sent you.", code="email_not_verified"
        )


# --- Login sessions ---------------------------------------------------------------------------


def authenticate(session: Session, email: str, password: str, code: str | None) -> User:
    user = session.scalar(select(User).where(User.email == email.lower()))
    if not security.verify_password(password, user.password_hash if user else None) or user is None:
        raise UnauthorizedError("Incorrect email or password.", code="invalid_credentials")
    # Only someone who knows the password learns anything below this line.
    _check_verified(user)
    if user.two_factor_enabled:
        if not code:
            raise UnauthorizedError("Enter the code from your authenticator app.", code="two_factor_required")
        if not _use_second_factor(session, user, code):
            raise UnauthorizedError(
                "That code is not right or was already used. Wait for the next one.",
                code="invalid_two_factor",
            )
    return user


def start_login(session: Session, user: User, user_agent: str | None) -> Login:
    return _issue(session, user, uuid.uuid4(), (user_agent or "")[:255] or None, utcnow())


def _issue(
    session: Session, user: User, family_id: uuid.UUID, user_agent: str | None, started_at: datetime
) -> Login:
    token = security.new_opaque_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=security.hash_token(token),
            family_id=family_id,
            expires_at=utcnow() + timedelta(days=get_settings().refresh_token_days),
            user_agent=user_agent,
            started_at=started_at,
        )
    )
    return Login(family_id, user, token)


def rotate_refresh_token(session: Session, token: str) -> Login:
    expired = UnauthorizedError("Your session has expired. Log in again.")
    row = session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == security.hash_token(token)).with_for_update()
    )
    if row is None or row.expires_at <= utcnow():
        raise expired
    if row.used_at and utcnow() - row.used_at > REUSE_GRACE:
        # An already rotated token came back, so a copy exists. End every session descended from it.
        session.execute(delete(RefreshToken).where(RefreshToken.family_id == row.family_id))
        session.commit()
        logger.warning("Refresh token reuse detected for user %s", row.user_id)
        raise expired
    user = session.get_one(User, row.user_id)
    _check_verified(user)
    row.used_at = row.used_at or utcnow()
    session.execute(
        delete(RefreshToken).where(RefreshToken.user_id == row.user_id, RefreshToken.expires_at <= utcnow())
    )
    return _issue(session, user, row.family_id, row.user_agent, row.started_at)


def login_exists(session: Session, login_id: uuid.UUID) -> bool:
    return bool(session.scalar(select(exists().where(RefreshToken.family_id == login_id))))


def list_logins(session: Session, user_id: uuid.UUID) -> list:
    last_used = func.max(RefreshToken.created_at)
    return list(
        session.execute(
            select(
                RefreshToken.family_id.label("id"),
                func.max(RefreshToken.user_agent).label("user_agent"),
                func.min(RefreshToken.started_at).label("started_at"),
                last_used.label("last_used_at"),
            )
            .where(RefreshToken.user_id == user_id)
            .group_by(RefreshToken.family_id)
            .having(func.max(RefreshToken.expires_at) > utcnow())
            .order_by(last_used.desc())
        )
    )


def end_login(session: Session, user_id: uuid.UUID, login_id: uuid.UUID) -> None:
    ended = session.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.family_id == login_id)
    )
    if not ended.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("This login has already ended.")


def end_session(session: Session, token: str) -> None:
    family = select(RefreshToken.family_id).where(RefreshToken.token_hash == security.hash_token(token))
    session.execute(delete(RefreshToken).where(RefreshToken.family_id.in_(family)))


def end_all_logins(session: Session, user: User, except_id: uuid.UUID | None = None) -> None:
    query = delete(RefreshToken).where(RefreshToken.user_id == user.id)
    if except_id:
        query = query.where(RefreshToken.family_id != except_id)
    else:
        user.token_version += 1
    session.execute(query)


# --- Passwords --------------------------------------------------------------------------------


def _set_password(session: Session, user: User, password: str) -> None:
    """Changing a password signs out every device and cancels outstanding reset links."""
    user.password_hash = security.hash_password(password)
    end_all_logins(session, user)
    session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))


def check_password(user: User, password: str) -> None:
    if not security.verify_password(password, user.password_hash):
        raise ValidationFailedError("Your password is incorrect.", code="wrong_password")


def change_password(session: Session, user: User, current: str, new: str) -> None:
    check_password(user, current)
    _set_password(session, user, new)


def request_password_reset(email: str) -> None:
    if not mail.available():
        raise ServiceUnavailableError(
            "Password reset by email is not set up on this server. Contact the administrator."
        )
    _queue_email("reset", email)


def reset_password(session: Session, token: str, password: str) -> None:
    user = _spend(session, PasswordResetToken, token, "reset")
    _set_password(session, user, password)
    # The link reached this address, which is exactly what verification proves.
    user.email_verified_at = user.email_verified_at or utcnow()


def delete_account(session: Session, user: User, password: str) -> None:
    """Delete the user and, through foreign keys, all their data, then their files."""
    check_password(user, password)
    keys = list(session.scalars(select(Document.storage_key).where(Document.user_id == user.id)))
    session.execute(delete(User).where(User.id == user.id))
    session.commit()
    remove_files(keys)


# --- Two-factor login -------------------------------------------------------------------------


def _use_second_factor(session: Session, user: User, code: str) -> bool:
    """Accept a code from the app or a recovery code. Neither works twice."""
    digits = code.replace(" ", "")
    if len(digits) == crypto.DIGITS and digits.isdecimal() and digits.isascii():
        # Locked so that two simultaneous requests cannot both use the same code.
        session.refresh(user, with_for_update=True)
        step = crypto.matching_step(crypto.decrypt(user.totp_secret or ""), digits, user.totp_last_step)
        if step is None:
            return False
        user.totp_last_step = step
        return True
    used = session.execute(
        delete(RecoveryCode).where(
            RecoveryCode.user_id == user.id, RecoveryCode.code_hash == crypto.hash_recovery_code(code)
        )
    )
    return bool(used.rowcount)  # type: ignore[attr-defined]


def begin_two_factor(user: User, password: str) -> tuple[str, str]:
    """Return a new secret and the address for its QR code. Nothing changes until a code confirms it."""
    check_password(user, password)
    if user.two_factor_enabled:
        raise ConflictError("Two-factor login is already on.")
    secret = crypto.new_totp_secret()
    user.totp_secret, user.totp_last_step = crypto.encrypt(secret), None
    return secret, crypto.totp_uri(secret, user.email)


def enable_two_factor(session: Session, user: User, code: str, login_id: uuid.UUID | None) -> list[str]:
    if user.two_factor_enabled:
        raise ConflictError("Two-factor login is already on.")
    if not user.totp_secret or not _use_second_factor(session, user, code):
        raise ValidationFailedError(
            "That code is not right. Check that your phone's clock is correct.", code="invalid_two_factor"
        )
    user.totp_enabled_at = utcnow()
    # Devices that logged in with the password alone have to log in again.
    end_all_logins(session, user, except_id=login_id)
    return _new_recovery_codes(session, user)


def disable_two_factor(session: Session, user: User, password: str, code: str) -> None:
    _confirm(session, user, password, code)
    user.totp_secret = user.totp_enabled_at = user.totp_last_step = None
    session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))


def replace_recovery_codes(session: Session, user: User, password: str, code: str) -> list[str]:
    _confirm(session, user, password, code)
    return _new_recovery_codes(session, user)


def _confirm(session: Session, user: User, password: str, code: str) -> None:
    check_password(user, password)
    if not user.two_factor_enabled:
        raise ConflictError("Two-factor login is off.")
    if not _use_second_factor(session, user, code):
        raise ValidationFailedError(
            "That code is not right or was already used. Wait for the next one.", code="invalid_two_factor"
        )


def _new_recovery_codes(session: Session, user: User) -> list[str]:
    session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    codes = [crypto.new_recovery_code() for _ in range(RECOVERY_CODES)]
    session.add_all(RecoveryCode(user_id=user.id, code_hash=crypto.hash_recovery_code(c)) for c in codes)
    return codes


def recovery_codes_left(session: Session, user_id: uuid.UUID) -> int:
    query = select(func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id == user_id)
    return session.scalar(query) or 0


# --- Personal access tokens -------------------------------------------------------------------


def create_api_token(session: Session, user_id: uuid.UUID, name: str) -> tuple[ApiToken, str]:
    count = session.scalar(select(func.count()).select_from(ApiToken).where(ApiToken.user_id == user_id)) or 0
    if count >= 10:
        raise ValidationFailedError("You can have up to 10 access tokens. Delete one you no longer use.")
    token = security.new_opaque_token(API_TOKEN_PREFIX)
    row = ApiToken(user_id=user_id, name=name, token_hash=security.hash_token(token))
    session.add(row)
    session.flush()
    return row, token


def user_for_api_token(session: Session, token: str) -> User:
    row = session.scalar(select(ApiToken).where(ApiToken.token_hash == security.hash_token(token)))
    if row is None:
        raise UnauthorizedError("This access token is not valid.")
    session.execute(update(ApiToken).where(ApiToken.id == row.id).values(last_used_at=utcnow()))
    user = session.get_one(User, row.user_id)
    _check_verified(user)
    return user
