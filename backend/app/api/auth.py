from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.rate_limit import hit, limit_by_ip
from app.core.security import create_access_token
from app.schemas import (
    ChangePasswordIn,
    EmailIn,
    EmailTokenIn,
    LoginIn,
    MessageResponse,
    PendingOut,
    RegisterIn,
    ResetPasswordIn,
    SessionOut,
    UserOut,
)
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "documind_refresh"
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]
UserAgent = Annotated[str | None, Header()]


def _session(response: Response, login: auth.Login) -> SessionOut:
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        login.refresh_token,
        max_age=settings.refresh_token_days * 86400,
        path="/api/auth",
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
    )
    return SessionOut(
        access_token=create_access_token(login.user.id, login.user.token_version, login.id),
        user=UserOut.model_validate(login.user),
    )


def forget_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/api/auth")


def limit_email(address: str) -> None:
    """Per address as well as per sender, so nobody can fill a stranger's inbox from many computers."""
    hit(f"email:{address.lower()}", 5, 3600)


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    responses={202: {"model": PendingOut, "description": "The address must be confirmed before logging in"}},
    dependencies=[Depends(limit_by_ip("register", 10, 3600))],
)
def register(
    data: RegisterIn, response: Response, session: SessionDep, user_agent: UserAgent = None
) -> SessionOut | PendingOut:
    """Create an account. When the server requires confirmed addresses, the reply is the same for an address
    that already has an account, and its owner is told by email."""
    if get_settings().require_email_verification:
        limit_email(data.email)
    user = auth.register(session, data.name, data.email, data.password)
    if user is None:
        response.status_code = status.HTTP_202_ACCEPTED
        return PendingOut(message="Check your email and open the link to finish.")
    return _session(response, auth.start_login(session, user, user_agent))


@router.post("/verify-email", dependencies=[Depends(limit_by_ip("verify", 20, 900))])
def verify_email(data: EmailTokenIn, session: SessionDep) -> MessageResponse:
    auth.verify_email(session, data.token)
    return MessageResponse(message="Your email address is confirmed.")


@router.post("/resend-verification", dependencies=[Depends(limit_by_ip("resend", 10, 900))])
def resend_verification(data: EmailIn) -> MessageResponse:
    """Always gives the same reply, so it cannot be used to find out who has an account."""
    limit_email(data.email)
    auth.resend_verification(data.email)
    return MessageResponse(message="If this address still needs confirming, a new link is on its way.")


@router.post("/login", dependencies=[Depends(limit_by_ip("login", 20, 300))])
def login(data: LoginIn, response: Response, session: SessionDep, user_agent: UserAgent = None) -> SessionOut:
    """With two-factor login on, the first try answers `two_factor_required`. Send it again with `code`."""
    # Per account as well as per address, so guesses spread over many addresses are slowed too.
    hit(f"login-account:{data.email.lower()}", 10, 900)
    user = auth.authenticate(session, data.email, data.password, data.code)
    return _session(response, auth.start_login(session, user, user_agent))


@router.post("/refresh")
def refresh(response: Response, session: SessionDep, token: RefreshCookie = None) -> SessionOut:
    """Exchange the refresh cookie for a new access token. The cookie is replaced each time."""
    if not token:
        raise UnauthorizedError("Log in to continue.")
    try:
        return _session(response, auth.rotate_refresh_token(session, token))
    except ForbiddenError as exc:
        # The server started to require confirmed addresses after this login.
        raise UnauthorizedError(exc.message, code=exc.code) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, session: SessionDep, token: RefreshCookie = None) -> None:
    if token:
        auth.end_session(session, token)
    forget_cookie(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(user: CurrentUser, response: Response, session: SessionDep) -> None:
    """End the login on every device, this one included."""
    auth.end_all_logins(session, user)
    forget_cookie(response)


@router.post("/forgot-password", dependencies=[Depends(limit_by_ip("forgot", 5, 900))])
def forgot_password(data: EmailIn) -> MessageResponse:
    """Always gives the same reply, so it cannot be used to find out who has an account."""
    limit_email(data.email)
    auth.request_password_reset(data.email)
    return MessageResponse(message="If an account uses this email, a reset link is on its way.")


@router.post("/reset-password", dependencies=[Depends(limit_by_ip("reset", 10, 900))])
def reset_password(data: ResetPasswordIn, session: SessionDep) -> MessageResponse:
    auth.reset_password(session, data.token, data.password)
    return MessageResponse(message="Your password was changed. Log in with the new one.")


@router.post("/change-password")
def change_password(
    data: ChangePasswordIn, user: CurrentUser, response: Response, session: SessionDep,
    user_agent: UserAgent = None,
) -> SessionOut:  # fmt: skip
    """Signs out every other device and returns a fresh session for this one."""
    hit(f"password:{user.id}", 10, 900)
    auth.change_password(session, user, data.current_password, data.new_password)
    return _session(response, auth.start_login(session, user, user_agent))
