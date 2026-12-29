"""Account emails: what they say, and sending them through SMTP.

Jobs carry only the address and the kind of email. The link is made here, just before sending, so a usable
token is never written to the queue, the database or a log.
"""

import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.db.base import session_scope, utcnow
from app.db.models import EmailVerificationToken, PasswordResetToken, User

logger = logging.getLogger(__name__)
Kind = Literal["register", "verify", "reset"]
RESET_LIFETIME = timedelta(minutes=30)
VERIFICATION_LIFETIME = timedelta(hours=24)

# No text chosen by whoever filled in the form, such as a name: that would let a stranger send their own message.
VERIFY = """Confirm that this address is yours to finish setting up DocuMind AI:
{link}

The link works once, for 24 hours. If you did not create an account, ignore this email."""

RESET = """Someone asked to reset the password of your DocuMind AI account. Choose a new one here:
{link}

The link works once, for 30 minutes. If this was not you, ignore this email and your password stays the same."""

EXISTS = """Someone tried to create a DocuMind AI account with this address, but you already have one. Log in here:
{link}

If you forgot your password you can reset it on that page. If this was not you, there is nothing to do."""


class MailError(Exception):
    """`retryable` is false when the server refused this message or these credentials for good."""

    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def available() -> bool:
    return bool(get_settings().smtp_host)


def send_account_email(kind: Kind, address: str) -> None:
    """Decide what, if anything, this address should receive, and send it.

    The request that queued this job never learns the outcome, so it cannot reveal who has an account.
    """
    base = get_settings().frontend_url.rstrip("/")
    with session_scope() as session:
        user = session.scalar(select(User).where(User.email == address))
        if user is None:
            return
        user_id = user.id
        if kind == "reset":
            token = _new_token(session, PasswordResetToken, user, RESET_LIFETIME)
            # In the fragment, so the token is not sent to servers or written to access logs.
            subject, body, link = "Reset your password", RESET, f"{base}/reset-password#token={token}"
        elif not user.email_verified:
            token = _new_token(session, EmailVerificationToken, user, VERIFICATION_LIFETIME)
            subject, body, link = "Confirm your email address", VERIFY, f"{base}/verify-email#token={token}"
        elif kind == "register":
            subject, body, link = "You already have an account", EXISTS, f"{base}/login"
        else:
            return
    send(address, subject, body.format(link=link))
    logger.info("Sent a %s email to user %s", kind, user_id)


def _new_token(
    session: Session, model: type[PasswordResetToken] | type[EmailVerificationToken], user: User,
    lifetime: timedelta,
) -> str:  # fmt: skip
    """Only the newest link works."""
    session.execute(delete(model).where(model.user_id == user.id))
    token = security.new_opaque_token()
    session.add(model(user_id=user.id, token_hash=security.hash_token(token), expires_at=utcnow() + lifetime))
    return token


def send(address: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        raise MailError("SMTP_HOST is not set", retryable=False)
    sender = settings.smtp_from or settings.smtp_username or "no-reply@localhost"
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, sender, address
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2].strip("> ") or "localhost")
    message.set_content(body)
    # Verifies the certificate and host name. smtplib does not unless it is given such a context.
    tls = ssl.create_default_context()
    try:
        if settings.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=20, context=tls
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=tls)
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
    except ssl.SSLCertVerificationError as exc:
        raise MailError(f"The mail server's certificate is not trusted: {exc.verify_message}", False) from exc
    except smtplib.SMTPAuthenticationError as exc:
        # 5xx means wrong credentials; 4xx means the server could not check them now.
        raise MailError(f"The mail server rejected the login ({exc.smtp_code})", exc.smtp_code < 500) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        code = max(code for code, _ in exc.recipients.values())
        raise MailError(f"The mail server refused the recipient ({code})", code < 500) from exc
    except smtplib.SMTPResponseException as exc:
        raise MailError(
            f"The mail server refused the message ({exc.smtp_code})", exc.smtp_code < 500
        ) from exc
    except smtplib.SMTPNotSupportedError as exc:
        raise MailError(f"The mail server does not support this setup: {exc}", False) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError(f"The mail server could not be reached ({type(exc).__name__})", True) from exc
