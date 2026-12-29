"""Creates, lists and scores generated material. The writing itself happens in background jobs."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, NotFoundError, ServiceUnavailableError, ValidationFailedError
from app.db.base import utcnow
from app.db.models import (
    MASTERED_BOX,
    Document,
    Flashcard,
    FlashcardDeck,
    JobStatus,
    Quiz,
    QuizAttempt,
    QuizKind,
    StudyPack,
    Summary,
)
from app.schemas import PackIn, QuizIn, StudyIn, SummaryIn
from app.services import activity
from app.services.documents import get_ready_documents
from app.services.jobs import QUEUE_DOWN, enqueue
from app.services.summaries import COMPARISON_KINDS, FORMATS
from app.worker import tasks

# Days until the next review after reaching each Leitner box.
REVIEW_DAYS = (0, 1, 3, 7, 16, 35)
KIND_LABEL = {QuizKind.MCQ: "Quiz", QuizKind.OPEN: "Important questions"}


def _start(session: Session, record: Any, task: Any) -> None:
    """Commit first so the worker can see the row, then queue."""
    session.commit()
    if not enqueue(task, record.id):
        record.status, record.error_message = JobStatus.FAILED, QUEUE_DOWN
        session.commit()


def owned(session: Session, model: Any, user_id: uuid.UUID, record_id: uuid.UUID, what: str) -> Any:
    record = session.scalar(select(model).where(model.id == record_id, model.user_id == user_id))
    if record is None:
        raise NotFoundError(f"This {what} does not exist or was deleted.")
    return record


def create_summary(session: Session, user_id: uuid.UUID, data: SummaryIn) -> Summary:
    spec = FORMATS[data.kind]
    documents = get_ready_documents(session, user_id, data.document_ids)
    if data.kind in COMPARISON_KINDS and len(documents) < 2:
        raise ValidationFailedError("Choose at least two documents to compare.")
    if len(documents) > 1 and not spec.multiple:
        raise ValidationFailedError(
            "This format works on one document. Choose a combined summary for several."
        )
    if spec.needs_focus and not data.focus:
        raise ValidationFailedError("Enter the concept you want explained.")
    names = documents[0].title if len(documents) == 1 else f"{len(documents)} documents"
    summary = Summary(
        user_id=user_id, kind=data.kind, length=data.length, language=data.language, focus=data.focus or None,
        title=f"{data.focus if spec.needs_focus else spec.title}: {names}"[:255], documents=documents,
    )  # fmt: skip
    session.add(summary)
    session.flush()
    page = "compare" if data.kind in COMPARISON_KINDS else "summaries"
    activity.record(session, user_id, "generated", summary.title, f"/{page}/{summary.id}")
    _start(session, summary, tasks.generate_summary)
    return summary


def _study_title(label: str, document: Document, section: str | None) -> str:
    return f"{label}: {section or document.title}"[:255]


def create_quiz(session: Session, user_id: uuid.UUID, data: QuizIn, pack_id: uuid.UUID | None = None) -> Quiz:
    document = get_ready_documents(session, user_id, [data.document_id])[0]
    quiz = Quiz(
        user_id=user_id, document=document, kind=data.kind, difficulty=data.difficulty, section=data.section,
        requested_count=data.count, pack_id=pack_id, title=_study_title(KIND_LABEL[data.kind], document, data.section),
    )  # fmt: skip
    session.add(quiz)
    session.flush()
    if pack_id is None:
        activity.record(session, user_id, "generated", quiz.title, f"/study/quizzes/{quiz.id}")
    _start(session, quiz, tasks.generate_quiz)
    return quiz


def create_deck(
    session: Session, user_id: uuid.UUID, data: StudyIn, pack_id: uuid.UUID | None = None
) -> FlashcardDeck:
    document = get_ready_documents(session, user_id, [data.document_id])[0]
    deck = FlashcardDeck(
        user_id=user_id, document=document, difficulty=data.difficulty, section=data.section,
        requested_count=data.count, pack_id=pack_id, title=_study_title("Flashcards", document, data.section),
    )  # fmt: skip
    session.add(deck)
    session.flush()
    if pack_id is None:
        activity.record(session, user_id, "generated", deck.title, f"/study/flashcards/{deck.id}")
    _start(session, deck, tasks.generate_deck)
    return deck


def create_pack(session: Session, user_id: uuid.UUID, data: PackIn) -> StudyPack:
    """One click for everything: summary, revision notes, flashcards, a quiz and exam questions."""
    document = get_ready_documents(session, user_id, [data.document_id])[0]
    pack = StudyPack(user_id=user_id, document=document, difficulty=data.difficulty)
    session.add(pack)
    session.flush()
    activity.record(session, user_id, "generated", f"Study pack: {document.title}", f"/study/packs/{pack.id}")
    summaries = [
        Summary(
            user_id=user_id, pack_id=pack.id, kind=kind, length="medium", documents=[document],
            title=f"{FORMATS[kind].title}: {document.title}"[:255],
        )
        for kind in ("short", "revision")
    ]  # fmt: skip
    session.add_all(summaries)
    for summary in summaries:
        _start(session, summary, tasks.generate_summary)
    create_quiz(
        session, user_id, QuizIn(document_id=document.id, difficulty=data.difficulty, count=8), pack.id
    )
    create_deck(
        session, user_id, StudyIn(document_id=document.id, difficulty=data.difficulty, count=10), pack.id
    )
    create_quiz(
        session, user_id,
        QuizIn(document_id=document.id, difficulty=data.difficulty, count=6, kind=QuizKind.OPEN), pack.id,
    )  # fmt: skip
    session.expire(pack)
    return pack


def retry(session: Session, record: Summary | Quiz | FlashcardDeck) -> None:
    if record.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise ValidationFailedError("Only failed or cancelled items can be retried.")
    record.status, record.progress, record.error_message = JobStatus.QUEUED, 0, None
    task = {Summary: tasks.generate_summary, Quiz: tasks.generate_quiz, FlashcardDeck: tasks.generate_deck}[
        type(record)
    ]
    _start(session, record, task)
    if record.status == JobStatus.FAILED:
        raise ServiceUnavailableError(QUEUE_DOWN)


def cancel(session: Session, record: Summary | Quiz | FlashcardDeck) -> None:
    """The worker notices after the model's current reply and stops."""
    session.refresh(record, with_for_update=True)
    if record.status not in tasks.RUNNING:
        raise ConflictError("This isn't being written any more.", code="not_running")
    record.status, record.error_message = JobStatus.CANCELLED, None


def submit_attempt(session: Session, quiz: Quiz, answers: dict[uuid.UUID, int]) -> QuizAttempt:
    if quiz.kind != QuizKind.MCQ or quiz.status != JobStatus.COMPLETED:
        raise ValidationFailedError("This quiz cannot be scored.")
    questions = {q.id: q for q in quiz.questions}
    for question_id, choice in answers.items():
        question = questions.get(question_id)
        if question is None or not 0 <= choice < len(question.options or []):
            raise ValidationFailedError("An answer does not match this quiz. Reload the page and try again.")
    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=quiz.user_id,
        answers={str(k): v for k, v in answers.items()},
        score=sum(questions[k].correct_index == v for k, v in answers.items()),
        total=len(questions),
    )
    session.add(attempt)
    activity.record(
        session,
        quiz.user_id,
        "completed",
        f"{quiz.title} ({attempt.score}/{attempt.total})",
        f"/study/quizzes/{quiz.id}",
    )
    session.flush()
    return attempt


def review_card(session: Session, user_id: uuid.UUID, card_id: uuid.UUID, knew_it: bool) -> Flashcard:
    card = session.scalar(
        select(Flashcard).join(FlashcardDeck).where(Flashcard.id == card_id, FlashcardDeck.user_id == user_id)
    )
    if card is None:
        raise NotFoundError("This flashcard does not exist or was deleted.")
    card.box = min(card.box + 1, len(REVIEW_DAYS) - 1) if knew_it else 0
    card.due_at = utcnow() + timedelta(days=REVIEW_DAYS[card.box])
    card.review_count += 1
    return card


def list_packs(session: Session, user_id: uuid.UUID, limit: int = 50) -> list[StudyPack]:
    query = (
        select(StudyPack)
        .options(
            selectinload(StudyPack.document),
            selectinload(StudyPack.summaries).selectinload(Summary.documents),
            selectinload(StudyPack.quizzes).selectinload(Quiz.questions),
            selectinload(StudyPack.quizzes).selectinload(Quiz.attempts),
            selectinload(StudyPack.decks).selectinload(FlashcardDeck.cards),
        )
        .where(StudyPack.user_id == user_id)
        .order_by(StudyPack.created_at.desc())
        .limit(limit)
    )
    return list(session.scalars(query))


def study_progress(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    attempts = session.execute(
        select(QuizAttempt.score, QuizAttempt.total, QuizAttempt.created_at, Quiz.title)
        .join(Quiz)
        .where(QuizAttempt.user_id == user_id)
        .order_by(QuizAttempt.created_at.desc())
    ).all()
    percents = [round(100 * a.score / a.total) for a in attempts if a.total]
    cards = session.execute(
        select(
            func.count().filter(Flashcard.review_count > 0),
            func.count().filter(Flashcard.box >= MASTERED_BOX),
            func.count().filter(Flashcard.due_at <= utcnow()),
        )
        .select_from(Flashcard)
        .join(FlashcardDeck)
        .where(FlashcardDeck.user_id == user_id)
    ).one()
    return {
        "quizzes_completed": len(attempts),
        "average_score": round(sum(percents) / len(percents), 1) if percents else None,
        "cards_reviewed": cards[0],
        "cards_mastered": cards[1],
        "cards_due": cards[2],
        "recent_scores": [
            {"quiz_title": a.title, "percent": p, "created_at": a.created_at}
            for a, p in list(zip(attempts, percents, strict=True))[:20][::-1]
        ],
    }
