from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.db.base import session_scope
from app.db.models import User
from app.services import auth

bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def get_session() -> Iterator[Session]:
    with session_scope() as session:
        yield session


# scope="function" commits before the response is sent, so a client that reads straight after a write
# sees it, and a failed commit becomes an error response rather than a false success.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def _user_from_session_token(request: Request, session: Session, token: str) -> User:
    user_id, version, login_id = decode_access_token(token)
    user = session.get(User, user_id)
    ended = login_id is not None and not auth.login_exists(session, login_id)
    if user is None or user.token_version != version or ended:
        raise UnauthorizedError("Your session has expired. Log in again.")
    request.state.login_id = login_id
    return user


def get_current_user(request: Request, session: SessionDep, credentials: Credentials) -> User:
    if credentials is None:
        raise UnauthorizedError("Log in to continue.")
    user = _user_from_session_token(request, session, credentials.credentials)
    rate_limit.hit(f"user:{user.id}", 300, 60)
    return user


def get_reader(request: Request, session: SessionDep, credentials: Credentials) -> User:
    """Accepts a login session or a personal access token. Use only on read and ask endpoints."""
    if credentials and credentials.credentials.startswith(auth.API_TOKEN_PREFIX):
        user = auth.user_for_api_token(session, credentials.credentials)
        rate_limit.hit(f"user:{user.id}", 300, 60)
        return user
    return get_current_user(request, session, credentials)


CurrentUser = Annotated[User, Depends(get_current_user, scope="function")]
Reader = Annotated[User, Depends(get_reader, scope="function")]


def limit_ai(user: Reader) -> None:
    rate_limit.hit(f"ai:{user.id}", 20, 60)


class Paging:
    def __init__(self, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
        self.limit = limit
        self.offset = offset


PagingDep = Annotated[Paging, Depends()]
