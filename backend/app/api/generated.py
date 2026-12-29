"""Summaries, comparisons, quizzes, flashcards and study packs."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import CurrentUser, PagingDep, SessionDep, limit_ai
from app.db.models import Flashcard, FlashcardDeck, JobStatus, Quiz, QuizKind, StudyPack, Summary
from app.schemas import (
    AttemptIn,
    AttemptOut,
    AttemptResult,
    CardOut,
    DeckDetail,
    DeckOut,
    PackIn,
    PackOut,
    Page,
    QuestionOut,
    QuestionWithAnswer,
    QuizDetail,
    QuizIn,
    QuizOut,
    ReviewIn,
    StudyIn,
    StudyProgress,
    SummaryDetail,
    SummaryIn,
    SummaryOut,
)
from app.services import generated
from app.services.summaries import COMPARISON_KINDS

router = APIRouter()
CREATED = status.HTTP_202_ACCEPTED
GONE = status.HTTP_204_NO_CONTENT


def _page(session: Session, query: Any, schema: Any, order: Any, paging: Any) -> Page:
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(order.desc()).limit(paging.limit).offset(paging.offset))
    return Page(
        items=[schema.model_validate(r) for r in rows], total=total, limit=paging.limit, offset=paging.offset
    )


# --- Summaries and comparisons ----------------------------------------------------------------


@router.get("/summaries", tags=["summaries"])
def list_summaries(
    user: CurrentUser, session: SessionDep, paging: PagingDep,
    group: Annotated[Literal["summary", "comparison"], Query()] = "summary", document_id: uuid.UUID | None = None,
) -> Page[SummaryOut]:  # fmt: skip
    comparison = Summary.kind.in_(COMPARISON_KINDS)
    query = (
        select(Summary)
        .options(selectinload(Summary.documents))
        .where(Summary.user_id == user.id, comparison if group == "comparison" else ~comparison)
    )
    if document_id:
        query = query.where(Summary.documents.any(id=document_id))
    return _page(session, query, SummaryOut, Summary.created_at, paging)


@router.post(
    "/summaries",
    status_code=CREATED,
    response_model=SummaryOut,
    tags=["summaries"],
    dependencies=[Depends(limit_ai)],
)
def create_summary(data: SummaryIn, user: CurrentUser, session: SessionDep) -> Summary:
    return generated.create_summary(session, user.id, data)


@router.get("/summaries/{summary_id}", response_model=SummaryDetail, tags=["summaries"])
def get_summary(summary_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Summary:
    return generated.owned(session, Summary, user.id, summary_id, "summary")


@router.post(
    "/summaries/{summary_id}/retry", status_code=CREATED, response_model=SummaryOut, tags=["summaries"]
)
def retry_summary(summary_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Summary:
    summary = generated.owned(session, Summary, user.id, summary_id, "summary")
    generated.retry(session, summary)
    return summary


@router.post("/summaries/{summary_id}/cancel", response_model=SummaryOut, tags=["summaries"])
def cancel_summary(summary_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Summary:
    record = generated.owned(session, Summary, user.id, summary_id, "summary")
    generated.cancel(session, record)
    return record


@router.delete("/summaries/{summary_id}", status_code=GONE, tags=["summaries"])
def delete_summary(summary_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(generated.owned(session, Summary, user.id, summary_id, "summary"))


# --- Quizzes ----------------------------------------------------------------------------------


@router.get("/quizzes", tags=["quizzes"])
def list_quizzes(
    user: CurrentUser, session: SessionDep, paging: PagingDep, kind: QuizKind | None = None
) -> Page[QuizOut]:
    query = (
        select(Quiz)
        .options(selectinload(Quiz.document), selectinload(Quiz.questions), selectinload(Quiz.attempts))
        .where(Quiz.user_id == user.id)
    )
    if kind:
        query = query.where(Quiz.kind == kind)
    return _page(session, query, QuizOut, Quiz.created_at, paging)


@router.post(
    "/quizzes",
    status_code=CREATED,
    response_model=QuizOut,
    tags=["quizzes"],
    dependencies=[Depends(limit_ai)],
)
def create_quiz(data: QuizIn, user: CurrentUser, session: SessionDep) -> Quiz:
    return generated.create_quiz(session, user.id, data)


@router.get("/quizzes/{quiz_id}", tags=["quizzes"])
def get_quiz(quiz_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> QuizDetail:
    quiz = generated.owned(session, Quiz, user.id, quiz_id, "quiz")
    schema = QuestionWithAnswer if quiz.kind == QuizKind.OPEN else QuestionOut
    ready = quiz.status == JobStatus.COMPLETED
    return QuizDetail(
        **QuizOut.model_validate(quiz).model_dump(),
        questions=[schema.model_validate(q) for q in quiz.questions] if ready else [],
        attempts=[AttemptOut.model_validate(a) for a in quiz.attempts],
    )


@router.post("/quizzes/{quiz_id}/attempts", status_code=status.HTTP_201_CREATED, tags=["quizzes"])
def submit_attempt(
    quiz_id: uuid.UUID, data: AttemptIn, user: CurrentUser, session: SessionDep
) -> AttemptResult:
    """Score the answers on the server and return the correct ones with explanations."""
    quiz = generated.owned(session, Quiz, user.id, quiz_id, "quiz")
    attempt = generated.submit_attempt(session, quiz, data.answers)
    return AttemptResult(
        **AttemptOut.model_validate(attempt).model_dump(),
        questions=[QuestionWithAnswer.model_validate(q) for q in quiz.questions],
    )


@router.post("/quizzes/{quiz_id}/retry", status_code=CREATED, response_model=QuizOut, tags=["quizzes"])
def retry_quiz(quiz_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Quiz:
    quiz = generated.owned(session, Quiz, user.id, quiz_id, "quiz")
    generated.retry(session, quiz)
    return quiz


@router.post("/quizzes/{quiz_id}/cancel", response_model=QuizOut, tags=["quizzes"])
def cancel_quiz(quiz_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Quiz:
    record = generated.owned(session, Quiz, user.id, quiz_id, "quiz")
    generated.cancel(session, record)
    return record


@router.delete("/quizzes/{quiz_id}", status_code=GONE, tags=["quizzes"])
def delete_quiz(quiz_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(generated.owned(session, Quiz, user.id, quiz_id, "quiz"))


# --- Flashcards -------------------------------------------------------------------------------


@router.get("/flashcards", tags=["flashcards"])
def list_decks(user: CurrentUser, session: SessionDep, paging: PagingDep) -> Page[DeckOut]:
    query = (
        select(FlashcardDeck)
        .options(selectinload(FlashcardDeck.document), selectinload(FlashcardDeck.cards))
        .where(FlashcardDeck.user_id == user.id)
    )
    return _page(session, query, DeckOut, FlashcardDeck.created_at, paging)


@router.post(
    "/flashcards",
    status_code=CREATED,
    response_model=DeckOut,
    tags=["flashcards"],
    dependencies=[Depends(limit_ai)],
)
def create_deck(data: StudyIn, user: CurrentUser, session: SessionDep) -> FlashcardDeck:
    return generated.create_deck(session, user.id, data)


@router.get("/flashcards/{deck_id}", response_model=DeckDetail, tags=["flashcards"])
def get_deck(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> FlashcardDeck:
    return generated.owned(session, FlashcardDeck, user.id, deck_id, "flashcard deck")


@router.post("/flashcards/cards/{card_id}/review", response_model=CardOut, tags=["flashcards"])
def review_card(card_id: uuid.UUID, data: ReviewIn, user: CurrentUser, session: SessionDep) -> Flashcard:
    """Record a review. Known cards return after longer gaps; missed cards return straight away."""
    return generated.review_card(session, user.id, card_id, data.knew_it)


@router.post("/flashcards/{deck_id}/retry", status_code=CREATED, response_model=DeckOut, tags=["flashcards"])
def retry_deck(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> FlashcardDeck:
    deck = generated.owned(session, FlashcardDeck, user.id, deck_id, "flashcard deck")
    generated.retry(session, deck)
    return deck


@router.post("/flashcards/{deck_id}/cancel", response_model=DeckOut, tags=["flashcards"])
def cancel_deck(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> FlashcardDeck:
    record = generated.owned(session, FlashcardDeck, user.id, deck_id, "flashcard deck")
    generated.cancel(session, record)
    return record


@router.delete("/flashcards/{deck_id}", status_code=GONE, tags=["flashcards"])
def delete_deck(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(generated.owned(session, FlashcardDeck, user.id, deck_id, "flashcard deck"))


# --- Study packs and progress -----------------------------------------------------------------


@router.get("/study/packs", response_model=list[PackOut], tags=["study"])
def list_packs(user: CurrentUser, session: SessionDep) -> list[StudyPack]:
    return generated.list_packs(session, user.id)


@router.post(
    "/study/packs",
    status_code=CREATED,
    response_model=PackOut,
    tags=["study"],
    dependencies=[Depends(limit_ai)],
)
def create_pack(data: PackIn, user: CurrentUser, session: SessionDep) -> StudyPack:
    return generated.create_pack(session, user.id, data)


@router.get("/study/packs/{pack_id}", response_model=PackOut, tags=["study"])
def get_pack(pack_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> StudyPack:
    return generated.owned(session, StudyPack, user.id, pack_id, "study pack")


@router.delete("/study/packs/{pack_id}", status_code=GONE, tags=["study"])
def delete_pack(pack_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    session.delete(generated.owned(session, StudyPack, user.id, pack_id, "study pack"))


@router.get("/study/progress", tags=["study"])
def progress(user: CurrentUser, session: SessionDep) -> StudyProgress:
    return StudyProgress(**generated.study_progress(session, user.id))
