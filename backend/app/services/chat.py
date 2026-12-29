"""Answers questions from documents: rewrite, retrieve, generate, verify, save.

`answer` yields events for streaming. Database sessions are short and never held open while a model is
generating, so a slow answer does not tie up a connection.
"""

import logging
import re
import time
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import AppError, ProviderError
from app.core.lease import Busy, lease
from app.db.base import session_scope, utcnow
from app.db.models import (
    AnswerOutcome,
    Conversation,
    ConversationScope,
    Document,
    DocumentStatus,
    Message,
    MessageCitation,
    MessageRole,
    User,
)
from app.providers.base import ChatMessage
from app.providers.registry import get_llm
from app.services import prompts
from app.services.ai import AIGateway
from app.services.citations import Citation, clean_markers, render_passages, verify
from app.services.retrieval import Passage, mostly_latin, opening_chunks, search
from app.services.serializers import citation_payload, message_payload

logger = logging.getLogger(__name__)

HISTORY_MESSAGES = 6
MAX_ANSWER_TOKENS = 1200
FEW_DOCUMENTS = 3
Event = dict[str, Any]

NOT_FOUND_TEXT = (
    "I couldn't find enough information about this in the selected documents. "
    "Try rephrasing the question, or add a document that covers it."
)


def answer(user_id: uuid.UUID, conversation_id: uuid.UUID, question: str) -> Iterator[Event]:
    """Save the question, then stream the answer. Errors become an `error` event, never a broken stream."""
    try:
        # One person opening many tabs must not keep everyone else waiting.
        with lease(f"answers:{user_id}", get_settings().max_answers_per_user):
            yield from _answer(user_id, conversation_id, question)
    except Busy:
        yield {
            "type": "error",
            "code": "too_many_answers",
            "message": "Other answers are still being written for you. Wait for one to finish, then ask again.",
        }


def _answer(user_id: uuid.UUID, conversation_id: uuid.UUID, question: str) -> Iterator[Event]:
    started = time.perf_counter()
    try:
        with session_scope() as session:
            conversation = session.get_one(Conversation, conversation_id)
            user = session.get_one(User, user_id)
            language = user.answer_language
            history = [
                ChatMessage(role=m.role.value, content=m.content)
                for m in session.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at.desc())
                    .limit(HISTORY_MESSAGES)
                )
            ][::-1]
            document_ids = _searchable(conversation)
            message = Message(conversation_id=conversation_id, role=MessageRole.USER, content=question)
            session.add(message)
            conversation.updated_at = utcnow()
            session.flush()
            user_message = message_payload(message)
        yield {"type": "question", "message": user_message}

        gateway = AIGateway(user_id, urgent=True)
        yield {"type": "status", "text": "Searching your documents"}
        query = _search_query(gateway, history, question)
        passages = _retrieve(gateway, user_id, query, document_ids)
        yield {"type": "status", "text": "Reading the best matches" if passages else "Finishing"}

        yield from _generate(gateway, conversation_id, question, query, history, passages, language, started)
    except AppError as exc:
        yield {"type": "error", "code": exc.code, "message": exc.message}
    except Exception:
        logger.exception("Answering failed")
        yield {"type": "error", "code": "internal_error", "message": "Something went wrong. Try again."}


def _searchable(conversation: Conversation) -> list[uuid.UUID] | None:
    if conversation.scope == ConversationScope.LIBRARY:
        return None
    return [d.id for d in conversation.documents if d.status == DocumentStatus.COMPLETED]


def _search_query(gateway: AIGateway, history: list[ChatMessage], question: str) -> str:
    """Follow-ups and other scripts need rewriting to search well. A first English question does not."""
    if not history and mostly_latin(question):
        return question
    transcript = "\n".join(f"{m['role']}: {m['content'][:600]}" for m in history[-4:])
    prompt = f"Conversation so far:\n{transcript or '(none)'}\n\nLatest message:\n{question}"
    try:
        rewritten = gateway.complete("rewrite", prompts.REWRITE, prompt, 150).strip()
    except ProviderError:
        # Rewriting only improves the search. The question itself still finds something useful.
        logger.warning("Query rewriting failed; searching with the original question")
        return question
    return rewritten.split("\n")[0].strip(' "')[:500] or question


def _retrieve(
    gateway: AIGateway, user_id: uuid.UUID, query: str, document_ids: list[uuid.UUID] | None
) -> dict[int, Passage]:
    settings = get_settings()
    limit = settings.context_chunks
    if document_ids and len(document_ids) > 1:
        limit = min(max(limit, 2 * len(document_ids)), 10)
    with session_scope() as session:
        found = search(session, gateway, user_id, query, document_ids, limit)
        if document_ids and len(document_ids) <= FEW_DOCUMENTS:
            # "Explain every section" or "What is this about?" resembles no passage closely, yet the person
            # said where to look. Keep the best matches whatever their score, and add the opening, which
            # usually holds the title, authors and purpose. The model still refuses if neither helps.
            related = list(found)
            present = {p.chunk_id for p in related}
            related += [
                p for p in opening_chunks(session, user_id, document_ids) if p.chunk_id not in present
            ]
        else:
            related = [p for p in found if p.similarity >= settings.min_similarity]
    return dict(enumerate(related, start=1))


def _generate(
    gateway: AIGateway,
    conversation_id: uuid.UUID,
    question: str,
    query: str,
    history: list[ChatMessage],
    passages: dict[int, Passage],
    language: str,
    started: float,
) -> Iterator[Event]:
    text = ""
    finished = False
    no_citations: list[Citation] = []
    try:
        if passages:
            system = f"{prompts.CHAT}\n{prompts.language_rule(language)}"
            prompt = f"{render_passages(passages)}\n\nQuestion: {question}"
            # Old markers refer to old passages, so they are removed from the history.
            turns = [ChatMessage(role=m["role"], content=clean_markers(m["content"], set())) for m in history]
            held = ""
            for piece in gateway.stream(
                "chat", system, [*turns, {"role": "user", "content": prompt}], MAX_ANSWER_TOKENS
            ):
                text += piece
                held += piece
                # Hold back the start until it cannot be the no-answer signal, so it never flashes up.
                if text.lstrip().startswith(prompts.NO_ANSWER):
                    break
                if not prompts.NO_ANSWER.startswith(text.strip()[: len(prompts.NO_ANSWER)]):
                    yield {"type": "token", "text": held}
                    held = ""
        finished = True
    finally:
        # Runs on normal completion and when the reader presses Stop, which closes this generator.
        if not finished and text.strip() and prompts.NO_ANSWER not in text:
            _save(
                gateway,
                conversation_id,
                query,
                clean_markers(text, set()),
                [],
                AnswerOutcome.UNVERIFIED,
                started,
                True,
            )

    if not text.strip() or text.lstrip().startswith(prompts.NO_ANSWER):
        content, citations, outcome = NOT_FOUND_TEXT, no_citations, AnswerOutcome.NOT_FOUND
    else:
        yield {"type": "status", "text": "Checking sources"}
        content, citations = verify(gateway, text.replace(prompts.NO_ANSWER, "").strip(), passages)
        outcome = AnswerOutcome.ANSWERED if citations else AnswerOutcome.UNVERIFIED
    yield {
        "type": "done",
        "message": _save(gateway, conversation_id, query, content, citations, outcome, started, False),
    }


def _save(
    gateway: AIGateway,
    conversation_id: uuid.UUID,
    query: str,
    content: str,
    citations: list[Citation],
    outcome: AnswerOutcome,
    started: float,
    stopped: bool,
) -> dict[str, Any]:
    with session_scope() as session:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise AppError("This conversation was deleted.", code="conversation_deleted")
        conversation.updated_at = utcnow()
        message = Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=content,
            outcome=outcome,
            stopped=stopped,
            search_query=query,
            model=get_llm().model,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        session.add(message)
        session.flush()
        # A cited document may have been deleted while the answer was being written.
        alive = set(
            session.scalars(
                select(Document.id).where(Document.id.in_([c.passage.document_id for c in citations]))
            )
        )
        for citation in citations:
            if citation.passage.document_id in alive:
                session.add(MessageCitation(message_id=message.id, **citation_payload(citation)))
        session.flush()
        session.refresh(message, ["citations"])
        return message_payload(message)


def title_from(question: str) -> str:
    title = re.sub(r"\s+", " ", question).strip()
    return title if len(title) <= 70 else title[:67].rsplit(" ", 1)[0] + "…"
