import json
import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, PagingDep, Reader, SessionDep, limit_ai
from app.db.models import Conversation
from app.schemas import (
    AskIn,
    ConversationDetail,
    ConversationIn,
    ConversationOut,
    ConversationUpdateIn,
    MessageOut,
    Page,
    QuestionIn,
)
from app.services import chat, conversations

router = APIRouter(tags=["chat"])


@router.post("/chat/ask", response_model=MessageOut, dependencies=[Depends(limit_ai)])
def ask(data: AskIn, user: Reader) -> dict:
    """Ask one question and wait for the complete, cited answer."""
    return conversations.ask_once(user.id, data.question, data.document_ids)


@router.post("/chat/{conversation_id}", response_class=StreamingResponse, dependencies=[Depends(limit_ai)])
def send_message(
    conversation_id: uuid.UUID, data: QuestionIn, user: CurrentUser, session: SessionDep
) -> StreamingResponse:
    """Stream an answer as Server-Sent Events: `question`, `status`, `token`, then `done` or `error`."""
    conversations.prepare_question(session, user.id, conversation_id, data.question)
    user_id = user.id

    def events() -> Iterator[str]:
        for event in chat.answer(user_id, conversation_id, data.question):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # Tells nginx not to collect the answer before passing it on.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", tags=["conversations"])
def list_conversations(
    user: CurrentUser,
    session: SessionDep,
    paging: PagingDep,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> Page[ConversationOut]:
    items, total = conversations.list_all(session, user.id, search, paging.limit, paging.offset)
    return Page(
        items=[ConversationOut.model_validate(c) for c in items],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.post(
    "/conversations",
    status_code=status.HTTP_201_CREATED,
    response_model=ConversationOut,
    tags=["conversations"],
)
def create_conversation(data: ConversationIn, user: CurrentUser, session: SessionDep) -> Conversation:
    return conversations.create(session, user.id, data)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail, tags=["conversations"])
def get_conversation(conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Conversation:
    return conversations.get(session, user.id, conversation_id, with_messages=True)


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut, tags=["conversations"])
def update_conversation(
    conversation_id: uuid.UUID, data: ConversationUpdateIn, user: CurrentUser, session: SessionDep
) -> Conversation:
    return conversations.update(session, conversations.get(session, user.id, conversation_id), data)


@router.delete(
    "/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["conversations"]
)
def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(conversations.get(session, user.id, conversation_id))
