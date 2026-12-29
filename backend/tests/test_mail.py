"""Sends through a real SMTP server on this machine, with and without encryption."""

import datetime
import ipaddress
import re
import socket
import ssl
from collections.abc import Iterator
from email import message_from_bytes, policy
from pathlib import Path

import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import SMTP, AuthResult
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy import select, update

from app.core import security
from app.core.config import Settings
from app.db.base import session_scope, utcnow
from app.db.models import EmailVerificationToken, PasswordResetToken, User
from app.services import mail
from app.worker import tasks
from tests.conftest import PASSWORD, Client


class Inbox:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []
        self.reply = "250 OK"
        self.attempts = 0

    async def handle_DATA(self, server, session, envelope) -> str:
        self.attempts += 1
        message = message_from_bytes(envelope.content, policy=policy.default)
        if self.reply.startswith("250"):
            self.messages.append((envelope.rcpt_tos[0], message["Subject"], message.get_content()))
        return self.reply

    def token(self) -> str:
        return re.search(r"#token=(\S+)", self.messages[-1][2]).group(1)


def certificate(folder: Path) -> tuple[Path, bytes]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    path = folder / "server.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    return path, cert.public_bytes(serialization.Encoding.DER)


def received_certificate(port: int) -> bytes | None:
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", port)) as plain, context.wrap_socket(plain) as secure:
        return secure.getpeercert(binary_form=True)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def inbox(settings) -> Iterator[Inbox]:
    handler = Inbox()
    port = free_port()
    controller = Controller(handler, hostname="127.0.0.1", port=port)
    controller.start()
    settings(
        smtp_host="127.0.0.1", smtp_port=port, smtp_security="none", smtp_from="DocuMind <app@example.com>"
    )
    yield handler
    controller.stop()


ACCOUNT = {"name": "Asha", "email": "asha@example.com", "password": PASSWORD}
LOGIN = {"email": "asha@example.com", "password": PASSWORD}


def code(response) -> str:
    return response.json()["error"]["code"]


def test_an_address_must_be_confirmed_before_logging_in(anonymous: Client, inbox: Inbox, settings):
    settings(require_email_verification=True)
    response = anonymous.post("/api/auth/register", json=ACCOUNT)
    assert response.status_code == 202 and "access_token" not in response.json()
    assert "documind_refresh" not in anonymous.cookies
    assert inbox.messages[0][:2] == ("asha@example.com", "Confirm your email address")
    assert "Asha" not in inbox.messages[0][2]  # nothing typed by whoever filled in the form

    assert code(anonymous.post("/api/auth/login", json=LOGIN)) == "email_not_verified"
    # Someone without the password cannot tell that the account exists.
    assert (
        code(anonymous.post("/api/auth/login", json=LOGIN | {"password": "wrong"})) == "invalid_credentials"
    )

    first = inbox.token()
    anonymous.post("/api/auth/resend-verification", json={"email": "ASHA@example.com"})
    second = inbox.token()
    assert first != second
    with session_scope() as session:
        assert session.scalar(select(EmailVerificationToken.token_hash)) == security.hash_token(second)

    verify = lambda token: anonymous.post("/api/auth/verify-email", json={"token": token})  # noqa: E731
    assert code(verify(first)) == "invalid_link"
    assert verify(second).status_code == 200
    assert code(verify(second)) == "invalid_link"  # works once
    session_response = anonymous.post("/api/auth/login", json=LOGIN)
    assert session_response.status_code == 200 and session_response.json()["user"]["email_verified"] is True


def test_expired_links_do_nothing(anonymous: Client, inbox: Inbox, settings):
    settings(require_email_verification=True)
    anonymous.post("/api/auth/register", json=ACCOUNT)
    verify = inbox.token()
    anonymous.post("/api/auth/forgot-password", json={"email": ACCOUNT["email"]})
    reset = inbox.token()
    with session_scope() as session:
        for model in (EmailVerificationToken, PasswordResetToken):
            session.execute(update(model).values(expires_at=utcnow()))
    assert code(anonymous.post("/api/auth/verify-email", json={"token": verify})) == "invalid_link"
    body = {"token": reset, "password": "a-brand-new-password"}
    assert code(anonymous.post("/api/auth/reset-password", json=body)) == "invalid_link"


def test_replies_do_not_reveal_who_has_an_account(anonymous: Client, inbox: Inbox, settings):
    settings(require_email_verification=True)
    new = anonymous.post("/api/auth/register", json=ACCOUNT)
    anonymous.post("/api/auth/verify-email", json={"token": inbox.token()})
    again = anonymous.post("/api/auth/register", json=ACCOUNT | {"password": "someone-elses-password"})
    assert (again.status_code, again.json()) == (new.status_code, new.json())
    assert inbox.messages[-1][1] == "You already have an account"
    assert anonymous.post("/api/auth/login", json=LOGIN).status_code == 200  # the password did not change

    sent = len(inbox.messages)
    for path in ("resend-verification", "forgot-password"):
        known = anonymous.post(f"/api/auth/{path}", json={"email": ACCOUNT["email"]})
        unknown = anonymous.post(f"/api/auth/{path}", json={"email": "nobody@example.com"})
        assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    # Only the reset: a confirmed address needs no second confirmation, and nobody@ does not exist.
    assert [m[1] for m in inbox.messages[sent:]] == ["Reset your password"]


def test_password_reset(alice: Client, anonymous: Client, inbox: Inbox):
    anonymous.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    body = {"token": inbox.token(), "password": "a-brand-new-password"}
    with session_scope() as session:
        assert session.scalar(select(PasswordResetToken.token_hash)) == security.hash_token(body["token"])
    assert anonymous.post("/api/auth/reset-password", json=body).status_code == 200
    login = lambda password: anonymous.post(  # noqa: E731
        "/api/auth/login", json={"email": "alice@example.com", "password": password}
    )
    assert login(PASSWORD).status_code == 401 and login("a-brand-new-password").status_code == 200
    # The link works once, logins from before are over, and using it proved the address.
    assert code(anonymous.post("/api/auth/reset-password", json=body)) == "invalid_link"
    assert alice.get("/api/users/me").status_code == 401
    with session_scope() as session:
        assert session.scalar(select(User)).email_verified


def test_turning_verification_on_later_asks_people_to_confirm(alice: Client, inbox: Inbox, settings):
    token = alice.post("/api/users/me/tokens", json={"name": "Desktop"}).json()["token"]
    settings(require_email_verification=True)
    assert code(alice.post("/api/auth/refresh")) == "email_not_verified"
    assert alice.get("/api/documents", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_without_a_mail_server_people_are_told(anonymous: Client):
    for path in ("resend-verification", "forgot-password"):
        response = anonymous.post(f"/api/auth/{path}", json={"email": "a@example.com"})
        assert response.status_code == 503 and "administrator" in response.json()["error"]["message"]
    with pytest.raises(ValueError, match="needs SMTP_HOST"):
        Settings(require_email_verification=True, smtp_host=None)


def test_one_inbox_cannot_be_flooded(anonymous: Client, inbox: Inbox, settings, monkeypatch):
    from app.core import rate_limit

    monkeypatch.setattr(rate_limit, "get_redis", lambda: (_ for _ in ()).throw(rate_limit.redis.RedisError()))
    monkeypatch.setattr(rate_limit, "_local", {})
    settings(rate_limit_enabled=True)
    body = {"email": "victim@example.com"}
    codes = [anonymous.post("/api/auth/resend-verification", json=body).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


def test_temporary_failures_are_retried_and_final_ones_are_not(alice: Client, inbox: Inbox, caplog, settings):
    send = lambda: tasks.send_account_email.apply(args=["reset", "alice@example.com"])  # noqa: E731
    inbox.reply = "451 try later"
    send()
    assert inbox.attempts == 1 + 5  # retries follow at once in tests, and after growing waits otherwise
    inbox.attempts, inbox.reply = 0, "550 no such user"
    send()
    assert inbox.attempts == 1 and "refused the message (550)" in caplog.text
    settings(smtp_port=free_port())
    send()
    assert "could not be reached" in caplog.text
    ours = " ".join(record.getMessage() for record in caplog.records if record.name.startswith("app."))
    assert ours and "token=" not in ours and "alice@example.com" not in ours


@pytest.mark.parametrize("mode", ["starttls", "ssl"])
def test_encryption_and_login_with_certificate_checks(tmp_path: Path, settings, monkeypatch, mode: str):
    pem, der = certificate(tmp_path)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(pem)
    handler, seen = Inbox(), []

    def check(server, session, envelope, mechanism, data) -> AuthResult:
        seen.append(session.ssl is not None or mode == "ssl")
        return AuthResult(success=(data.login, data.password) == (b"app", b"right-password"), handled=False)

    class Server(Controller):
        def factory(self) -> SMTP:
            tls = {"tls_context": context, "require_starttls": True} if mode == "starttls" else {}
            return SMTP(
                handler, authenticator=check, auth_required=True, auth_require_tls=mode == "starttls", **tls
            )

    port = free_port()
    server = Server(handler, hostname="127.0.0.1", port=port, ssl_context=context if mode == "ssl" else None)
    # The controller checks itself with a plain connection, which a TLS server refuses.
    monkeypatch.setattr(server, "_trigger_server", server._factory_invoker)
    server.start()
    try:
        if mode == "ssl" and received_certificate(port) != der:
            pytest.skip("Security software here replaces certificates. CI and the container run this.")
        settings(
            smtp_host="127.0.0.1", smtp_port=port, smtp_security=mode,
            smtp_username="app", smtp_password="right-password",
        )  # fmt: skip
        # A certificate nobody vouches for must be refused before the password is sent.
        with pytest.raises(mail.MailError, match="not trusted") as caught:
            mail.send("a@example.com", "Hi", "Text")
        assert not caught.value.retryable and seen == []

        trusted = ssl.create_default_context(cafile=str(pem))
        monkeypatch.setattr(mail.ssl, "create_default_context", lambda: trusted)
        mail.send("a@example.com", "Hi", "Text")
        assert handler.messages[0][:2] == ("a@example.com", "Hi") and seen == [True]

        settings(smtp_password="wrong")
        with pytest.raises(mail.MailError, match="rejected the login") as caught:
            mail.send("a@example.com", "Hi", "Text")
        assert not caught.value.retryable
    finally:
        server.stop()
