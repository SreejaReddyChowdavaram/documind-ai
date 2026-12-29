from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select, text

from app.api.deps import CurrentUser, PagingDep, SessionDep
from app.core.config import get_settings
from app.core.rate_limit import get_redis
from app.db.base import get_engine
from app.db.models import Activity
from app.schemas import ActivityOut, AnalyticsOut, AppInfoOut, DashboardOut, HealthOut, Page, UsageOut
from app.services import analytics, mail

router = APIRouter()
Days = Annotated[int, Query(ge=7, le=365)]


@router.get("/analytics/dashboard", tags=["analytics"])
def dashboard(user: CurrentUser, session: SessionDep) -> DashboardOut:
    return DashboardOut.model_validate(analytics.dashboard(session, user.id), from_attributes=True)


@router.get("/analytics", tags=["analytics"])
def get_analytics(user: CurrentUser, session: SessionDep, days: Days = 30) -> AnalyticsOut:
    return AnalyticsOut.model_validate(analytics.analytics(session, user.id, days))


@router.get("/analytics/activity", tags=["analytics"])
def activity(user: CurrentUser, session: SessionDep, paging: PagingDep) -> Page[ActivityOut]:
    query = select(Activity).where(Activity.user_id == user.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Activity.created_at.desc()).limit(paging.limit).offset(paging.offset)
    )
    return Page(
        items=[ActivityOut.model_validate(r) for r in rows],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.get("/usage", tags=["usage"])
def usage(user: CurrentUser, session: SessionDep, days: Days = 30) -> UsageOut:
    return UsageOut.model_validate(analytics.usage(session, user.id, days))


@router.get("/health", tags=["system"])
def health(response: Response) -> HealthOut:
    """Readiness. The database is essential; without the queue only new processing is affected."""
    database = queue = True
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        database = False
        response.status_code = 503
    try:
        get_redis().ping()
    except Exception:
        queue = False
    return HealthOut(status="ok" if database and queue else "degraded", database=database, queue=queue)


@router.get("/info", tags=["system"])
def info() -> AppInfoOut:
    """Public facts the interface needs, including which AI provider handles documents."""
    settings = get_settings()
    return AppInfoOut(
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        embedding_provider=settings.embedding_provider,
        embedding_model=settings.embedding_model,
        is_mock="mock" in (settings.llm_provider, settings.embedding_provider),
        ocr_available=settings.ocr_provider != "none",
        max_upload_mb=settings.max_upload_mb,
        password_reset_available=mail.available(),
        email_verification_required=settings.require_email_verification,
    )
