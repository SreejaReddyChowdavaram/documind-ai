import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import NotFoundError, ProviderError, RateLimitedError
from app.db.base import session_scope, utcnow
from app.db.models import Conversation, ConversationScope, Message, MessageCitation
from app.schemas import ConversationIn, ConversationUpdateIn
from app.services import activity, chat
from app.services.documents import get_ready_documents

DEFAULT_TITLE = "New conversation"


def create(session: Session, user_id: uuid.UUID, data: ConversationIn) -> Conversation:
    conversation = Conversation(
        user_id=user_id,
        title=data.title.strip() or DEFAULT_TITLE,
        scope=ConversationScope.SELECTED if data.document_ids else ConversationScope.LIBRARY,
        documents=get_ready_documents(session, user_id, data.document_ids),
    )
    session.add(conversation)
    session.flush()
    return conversation


def get(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, with_messages: bool = False
) -> Conversation:
    query = select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    if with_messages:
        query = query.options(
            selectinload(Conversation.documents),
            selectinload(Conversation.messages)
            .selectinload(Message.citations)
            .selectinload(MessageCitation.document),
        )
    conversation = session.scalar(query)
    if conversation is None:
        raise NotFoundError("This conversation does not exist or was deleted.")
    return conversation


def list_all(
    session: Session, user_id: uuid.UUID, search: str | None, limit: int, offset: int
) -> tuple[list[Conversation], int]:
    query = select(Conversation).where(Conversation.user_id == user_id)
    if search:
        query = query.where(
            or_(
                Conversation.title.icontains(search, autoescape=True),
                Conversation.messages.any(Message.content.icontains(search, autoescape=True)),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.options(selectinload(Conversation.documents))
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def update(session: Session, conversation: Conversation, data: ConversationUpdateIn) -> Conversation:
    if data.title is not None:
        conversation.title = data.title
    if data.document_ids is not None:
        conversation.documents = get_ready_documents(session, conversation.user_id, data.document_ids)
        conversation.scope = ConversationScope.SELECTED if data.document_ids else ConversationScope.LIBRARY
    return conversation


def prepare_question(session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, question: str) -> None:
    """Check access, name a new conversation after its first question, and log the activity."""
    conversation = get(session, user_id, conversation_id)
    if conversation.title == DEFAULT_TITLE:
        conversation.title = chat.title_from(question)
    conversation.updated_at = utcnow()
    activity.record(session, user_id, "asked", question, f"/chat/{conversation.id}")


def ask_once(user_id: uuid.UUID, question: str, document_ids: list[uuid.UUID]) -> dict[str, Any]:
    """Answer one question for an API client. The exchange is kept as a normal conversation."""
    with session_scope() as session:
        conversation_id = create(session, user_id, ConversationIn(document_ids=document_ids)).id
        prepare_question(session, user_id, conversation_id, question)
    for event in chat.answer(user_id, conversation_id, question):
        if event["type"] == "error":
            if event["code"] == "too_many_answers":
                raise RateLimitedError(event["message"], code=event["code"])
            raise ProviderError(event["message"])
        if event["type"] == "done":
            return event["message"]
    raise ProviderError("The answer could not be completed. Try again.")
