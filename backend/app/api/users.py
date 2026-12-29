import uuid

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from app.api.auth import forget_cookie
from app.api.deps import CurrentUser, SessionDep
from app.core.rate_limit import hit
from app.db.models import ApiToken, User
from app.schemas import (
    ApiTokenCreated,
    ApiTokenIn,
    ApiTokenOut,
    DeviceOut,
    PasswordIn,
    RecoveryCodesOut,
    TwoFactorCodeIn,
    TwoFactorConfirmIn,
    TwoFactorOut,
    TwoFactorSetupOut,
    UserOut,
    UserUpdateIn,
)
from app.services import auth, generated

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(data: UserUpdateIn, user: CurrentUser) -> User:
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    return user


@router.post("/me/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(data: PasswordIn, user: CurrentUser, response: Response, session: SessionDep) -> None:
    """Permanently delete the account, documents, chats and stored files."""
    hit(f"password:{user.id}", 10, 900)
    auth.delete_account(session, user, data.password)
    forget_cookie(response)


# --- Devices ----------------------------------------------------------------------------------


@router.get("/me/sessions")
def list_sessions(request: Request, user: CurrentUser, session: SessionDep) -> list[DeviceOut]:
    return [
        DeviceOut(**row._mapping, current=row.id == request.state.login_id)
        for row in auth.list_logins(session, user.id)
    ]


@router.delete("/me/sessions/{login_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_session(login_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Log one device out. It stops working at once, not when its access token expires."""
    auth.end_login(session, user.id, login_id)


# --- Two-factor login -------------------------------------------------------------------------


@router.get("/me/two-factor")
def two_factor(user: CurrentUser, session: SessionDep) -> TwoFactorOut:
    return TwoFactorOut(
        enabled=user.two_factor_enabled, recovery_codes_left=auth.recovery_codes_left(session, user.id)
    )


@router.post("/me/two-factor/setup")
def set_up_two_factor(data: PasswordIn, user: CurrentUser) -> TwoFactorSetupOut:
    """Start setting up. Nothing changes at login until `/enable` has confirmed a code."""
    hit(f"password:{user.id}", 10, 900)
    secret, uri = auth.begin_two_factor(user, data.password)
    return TwoFactorSetupOut(secret=secret, uri=uri)


@router.post("/me/two-factor/enable")
def enable_two_factor(
    data: TwoFactorCodeIn, request: Request, user: CurrentUser, session: SessionDep
) -> RecoveryCodesOut:
    """Turn it on, log out other devices and return recovery codes. They are shown only this once."""
    hit(f"password:{user.id}", 10, 900)
    return RecoveryCodesOut(codes=auth.enable_two_factor(session, user, data.code, request.state.login_id))


@router.post("/me/two-factor/disable", status_code=status.HTTP_204_NO_CONTENT)
def disable_two_factor(data: TwoFactorConfirmIn, user: CurrentUser, session: SessionDep) -> None:
    hit(f"password:{user.id}", 10, 900)
    auth.disable_two_factor(session, user, data.password, data.code)


@router.post("/me/two-factor/recovery-codes")
def replace_recovery_codes(
    data: TwoFactorConfirmIn, user: CurrentUser, session: SessionDep
) -> RecoveryCodesOut:
    """Return new recovery codes. The old ones stop working."""
    hit(f"password:{user.id}", 10, 900)
    return RecoveryCodesOut(codes=auth.replace_recovery_codes(session, user, data.password, data.code))


# --- Personal access tokens -------------------------------------------------------------------


@router.get("/me/tokens", response_model=list[ApiTokenOut])
def list_tokens(user: CurrentUser, session: SessionDep) -> list[ApiToken]:
    return list(
        session.scalars(select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at))
    )


@router.post("/me/tokens", status_code=status.HTTP_201_CREATED)
def create_token(data: ApiTokenIn, user: CurrentUser, session: SessionDep) -> ApiTokenCreated:
    """The token is returned once and only its hash is stored."""
    row, token = auth.create_api_token(session, user.id, data.name)
    return ApiTokenCreated(**ApiTokenOut.model_validate(row).model_dump(), token=token)


@router.delete("/me/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_token(token_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(generated.owned(session, ApiToken, user.id, token_id, "access token"))
