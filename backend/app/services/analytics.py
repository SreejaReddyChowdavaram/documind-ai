"""Dashboard, analytics and usage figures. Every number is a query over the user's own rows."""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Date, Integer, cast, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.db.base import utcnow
from app.db.models import (
    Activity,
    AnswerOutcome,
    Conversation,
    Document,
    DocumentStatus,
    Message,
    MessageCitation,
    MessageRole,
    Summary,
    UsageRecord,
)
from app.services.ai import tokens_used_today
from app.services.documents import storage_used, uploads_today

MB = 1024 * 1024


def _status_counts(session: Session, user_id: uuid.UUID) -> dict[str, int]:
    rows = session.execute(
        select(Document.status, func.count()).where(Document.user_id == user_id).group_by(Document.status)
    )
    counts = dict.fromkeys((s.value for s in DocumentStatus), 0)
    counts.update({status.value: count for status, count in rows})
    return counts


def _count(session: Session, query: Any) -> int:
    return session.scalar(select(func.count()).select_from(query.subquery())) or 0


def _user_messages(user_id: uuid.UUID, role: MessageRole) -> Any:
    return (
        select(Message.id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, Message.role == role)
    )


def dashboard(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    counts = _status_counts(session, user_id)
    return {
        "documents_total": sum(counts.values()),
        "documents_ready": counts["completed"],
        "documents_processing": counts["uploaded"] + counts["queued"] + counts["processing"],
        "documents_failed": counts["failed"],
        "conversations_total": _count(
            session, select(Conversation.id).where(Conversation.user_id == user_id)
        ),
        "questions_total": _count(session, _user_messages(user_id, MessageRole.USER)),
        "summaries_total": _count(session, select(Summary.id).where(Summary.user_id == user_id)),
        "storage_bytes": storage_used(session, user_id),
        "storage_limit_bytes": get_settings().storage_quota_mb * MB,
        "recent_documents": list(
            session.scalars(
                select(Document)
                .options(selectinload(Document.collections))
                .where(Document.user_id == user_id)
                .order_by(Document.created_at.desc())
                .limit(6)
            )
        ),
        "recent_activity": list(
            session.scalars(
                select(Activity)
                .where(Activity.user_id == user_id)
                .order_by(Activity.created_at.desc())
                .limit(8)
            )
        ),
    }


def _fill_days(rows: Iterable[Any], days: int, key: str) -> list[dict[str, Any]]:
    """Include days without activity, so a chart shows real gaps instead of joining across them."""
    values: dict[date, int] = {row[0]: int(row[1]) for row in rows}
    today = utcnow().date()
    window = [today - timedelta(days=days - 1 - i) for i in range(days)]
    return [{"day": day, key: values.get(day, 0)} for day in window]


def _utc_day(column: Any) -> Any:
    return cast(func.timezone("UTC", column), Date)


def analytics(session: Session, user_id: uuid.UUID, days: int) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    upload_day, question_day = _utc_day(Document.created_at), _utc_day(Message.created_at)
    uploads = session.execute(
        select(upload_day, func.count())
        .where(Document.user_id == user_id, Document.created_at >= since)
        .group_by(upload_day)
    )
    mine = Message.conversation_id == Conversation.id
    questions = session.execute(
        select(question_day, func.count())
        .join(Conversation, mine)
        .where(Conversation.user_id == user_id, Message.role == MessageRole.USER, Message.created_at >= since)
        .group_by(question_day)
    )
    outcomes = {
        str(outcome): count
        for outcome, count in session.execute(
            select(Message.outcome, func.count())
            .join(Conversation, mine)
            .where(Conversation.user_id == user_id, Message.outcome.is_not(None), Message.created_at >= since)
            .group_by(Message.outcome)
        )
    }
    latency = session.scalar(
        select(func.avg(Message.latency_ms))
        .join(Conversation, mine)
        .where(
            Conversation.user_id == user_id,
            Message.outcome == AnswerOutcome.ANSWERED,
            Message.created_at >= since,
        )
    )
    supported = session.scalar(
        select(func.avg(cast(MessageCitation.supported, Integer)))
        .join(Document, Document.id == MessageCitation.document_id)
        .where(Document.user_id == user_id)
    )
    return {
        "days": days,
        "uploads": _fill_days(uploads, days, "count"),
        "questions": _fill_days(questions, days, "count"),
        "documents_by_status": _status_counts(session, user_id),
        "file_types": [
            {"file_type": t, "count": c, "bytes": int(b)}
            for t, c, b in session.execute(
                select(Document.file_type, func.count(), func.sum(Document.size_bytes))
                .where(Document.user_id == user_id)
                .group_by(Document.file_type)
                .order_by(func.sum(Document.size_bytes).desc())
            )
        ],
        "top_documents": [
            {"id": i, "title": t, "citations": c}
            for i, t, c in session.execute(
                select(Document.id, Document.title, func.count(MessageCitation.id))
                .join(MessageCitation, MessageCitation.document_id == Document.id)
                .where(Document.user_id == user_id)
                .group_by(Document.id)
                .order_by(func.count(MessageCitation.id).desc(), Document.title)
                .limit(8)
            )
        ],
        "outcomes": {o.value: outcomes.get(o.value, 0) for o in AnswerOutcome},
        "average_answer_seconds": round(float(latency) / 1000, 1) if latency is not None else None,
        "supported_citation_rate": round(float(supported), 3) if supported is not None else None,
    }


def usage(session: Session, user_id: uuid.UUID, days: int) -> dict[str, Any]:
    settings = get_settings()
    since = utcnow() - timedelta(days=days)
    mine = (UsageRecord.user_id == user_id, UsageRecord.created_at >= since)
    day = _utc_day(UsageRecord.created_at)
    tokens = UsageRecord.input_tokens + UsageRecord.output_tokens
    operations: list[dict[str, Any]] = [
        {
            "operation": row[0], "calls": row[1], "failed": row[2], "input_tokens": int(row[3]),
            "output_tokens": int(row[4]), "cost_usd": round(float(row[5]), 6), "average_latency_ms": int(row[6]),
        }
        for row in session.execute(
            select(
                UsageRecord.operation, func.count(), func.count().filter(UsageRecord.success.is_(False)),
                func.sum(UsageRecord.input_tokens), func.sum(UsageRecord.output_tokens),
                func.sum(UsageRecord.cost_usd), func.avg(UsageRecord.latency_ms),
            )
            .where(*mine)
            .group_by(UsageRecord.operation)
            .order_by(func.sum(tokens).desc())
        )
    ]  # fmt: skip
    return {
        "days": days,
        "tokens_today": tokens_used_today(user_id),
        "daily_token_limit": settings.daily_token_limit,
        "uploads_today": uploads_today(session, user_id),
        "daily_upload_limit": settings.daily_upload_limit,
        "storage_bytes": storage_used(session, user_id),
        "storage_limit_bytes": settings.storage_quota_mb * MB,
        "cost_usd": round(sum(o["cost_usd"] for o in operations), 6),
        "daily": _fill_days(
            session.execute(select(day, func.sum(tokens)).where(*mine).group_by(day)), days, "tokens"
        ),
        "operations": operations,
    }
