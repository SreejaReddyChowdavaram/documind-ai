import enum
import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import EMBEDDING_DIM
from app.db.base import Base, CreatedMixin, UUIDMixin, utcnow

# A flashcard counts as mastered once it has been recalled this many times in a row.
MASTERED_BOX = 4


def _enum(cls: type[enum.StrEnum]) -> Enum:
    """Store enum values as checked text: readable in SQL and simple to extend in a migration."""
    return Enum(
        cls,
        native_enum=False,
        length=20,
        values_callable=lambda e: [m.value for m in e],
        create_constraint=True,
        name=cls.__name__.lower(),
    )


def _user_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class DocumentStatus(enum.StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScanStatus(enum.StrEnum):
    """Whether malware was looked for. Files are served and read only when `not_scanned` or `clean`."""

    NOT_SCANNED = "not_scanned"  # no scanner was set up when the file was added
    PENDING = "pending"
    CLEAN = "clean"
    INFECTED = "infected"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ConversationScope(enum.StrEnum):
    LIBRARY = "library"
    SELECTED = "selected"


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class AnswerOutcome(enum.StrEnum):
    ANSWERED = "answered"  # at least one citation points at a retrieved passage
    NOT_FOUND = "not_found"  # the documents do not contain enough to answer
    UNVERIFIED = "unverified"  # the model answered but nothing could be traced to a source


class Difficulty(enum.StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class QuizKind(enum.StrEnum):
    MCQ = "mcq"
    OPEN = "open"


# --- Accounts ---------------------------------------------------------------------------------


class User(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Raised on password change or "log out everywhere", which invalidates every issued access token.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    answer_language: Mapped[str] = mapped_column(String(20), default="auto")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Encrypted. Present but not enabled while the person is still setting two-factor up.
    totp_secret: Mapped[str | None] = mapped_column(String(255))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last accepted time step, so a code that was seen in use cannot be used again.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def two_factor_enabled(self) -> bool:
        return self.totp_enabled_at is not None


class RefreshToken(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = _user_fk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Every rotation stays in one family, so reuse of an old token can revoke the whole login.
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Copied to each replacement, so a login can be shown with its device and start time.
    user_agent: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EmailedToken(UUIDMixin, CreatedMixin):
    """A link sent by email. Only its hash is stored, and the row is deleted when it is used."""

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PasswordResetToken(EmailedToken, Base):
    __tablename__ = "password_reset_tokens"


class EmailVerificationToken(EmailedToken, Base):
    __tablename__ = "email_verification_tokens"


class RecoveryCode(UUIDMixin, CreatedMixin, Base):
    """A one-time replacement for a two-factor code. Deleted when used."""

    __tablename__ = "recovery_codes"

    user_id: Mapped[uuid.UUID] = _user_fk()
    code_hash: Mapped[str] = mapped_column(String(64))


class ApiToken(UUIDMixin, CreatedMixin, Base):
    """Personal token for the MCP server. Accepted only by read and ask endpoints."""

    __tablename__ = "api_tokens"

    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Documents --------------------------------------------------------------------------------

collection_documents = Table(
    "collection_documents",
    Base.metadata,
    Column("collection_id", ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True),
)

conversation_documents = Table(
    "conversation_documents",
    Base.metadata,
    Column("conversation_id", ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True),
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True),
)

summary_documents = Table(
    "summary_documents",
    Base.metadata,
    Column("summary_id", ForeignKey("summaries.id", ondelete="CASCADE"), primary_key=True),
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Document(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "sha256", name="uq_documents_user_sha256"),
        Index("ix_documents_user_created", "user_id", "created_at"),
        Index("ix_documents_tags", "tags", postgresql_using="gin"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255))
    status: Mapped[DocumentStatus] = mapped_column(_enum(DocumentStatus), default=DocumentStatus.UPLOADED)
    stage: Mapped[str | None] = mapped_column(String(80))
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    word_count: Mapped[int | None] = mapped_column(Integer)
    used_ocr: Mapped[bool] = mapped_column(Boolean, default=False)
    scan_status: Mapped[ScanStatus] = mapped_column(_enum(ScanStatus), default=ScanStatus.NOT_SCANNED)
    scan_result: Mapped[str | None] = mapped_column(String(255))  # what the scanner named
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    collections: Mapped[list["Collection"]] = relationship(
        secondary=collection_documents, back_populates="documents"
    )


class DocumentPage(UUIDMixin, Base):
    """One citable unit of a document: a PDF page, slide, sheet range, section or image.

    `page_number` is set only where the source format really has pages or slides.
    """

    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "position", name="uq_document_pages_position"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(200))
    page_number: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    ocr: Mapped[bool] = mapped_column(Boolean, default=False)


class DocumentChunk(UUIDMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_index"),
        Index("ix_document_chunks_search", "search_vector", postgresql_using="gin"),
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    # Copied from the document so every search filters on ownership without depending on a join.
    user_id: Mapped[uuid.UUID] = _user_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_pages.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str] = mapped_column(String(100))
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(section, '') || ' ' || text)", persisted=True),
        deferred=True,
    )

    document: Mapped[Document] = relationship()
    page: Mapped[DocumentPage] = relationship()


class DocumentNote(UUIDMixin, Base):
    """Condensed notes for a run of chunks. Built once and reused by every summary format."""

    __tablename__ = "document_notes"
    __table_args__ = (UniqueConstraint("document_id", "position", name="uq_document_notes_position"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    first_chunk: Mapped[int] = mapped_column(Integer)
    last_chunk: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class Collection(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "collections"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_collections_user_name"),)

    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500), default="")

    documents: Mapped[list[Document]] = relationship(
        secondary=collection_documents, back_populates="collections", order_by=Document.title
    )

    @property
    def document_count(self) -> int:
        return len(self.documents)


# --- Chat -------------------------------------------------------------------------------------


class Conversation(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = _user_fk()
    title: Mapped[str] = mapped_column(String(200))
    # Kept separately from the selected documents: deleting the last selected document must leave
    # an empty scope, never silently widen the chat to the whole library.
    scope: Mapped[ConversationScope] = mapped_column(_enum(ConversationScope))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    documents: Mapped[list[Document]] = relationship(
        secondary=conversation_documents, order_by=Document.title
    )
    messages: Mapped[list["Message"]] = relationship(
        order_by="Message.created_at", passive_deletes=True, back_populates="conversation"
    )


class Message(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MessageRole] = mapped_column(_enum(MessageRole))
    content: Mapped[str] = mapped_column(Text)
    # Null for user messages.
    outcome: Mapped[AnswerOutcome | None] = mapped_column(_enum(AnswerOutcome))
    stopped: Mapped[bool] = mapped_column(Boolean, default=False)
    search_query: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int | None] = mapped_column(Integer)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    citations: Mapped[list["MessageCitation"]] = relationship(
        order_by="MessageCitation.marker", passive_deletes=True
    )


class MessageCitation(UUIDMixin, Base):
    __tablename__ = "message_citations"
    __table_args__ = (UniqueConstraint("message_id", "marker", name="uq_message_citations_marker"),)

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    marker: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    # Reprocessing replaces chunks; the page position and quote keep the citation usable.
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(200))
    quote: Mapped[str] = mapped_column(Text)
    supported: Mapped[bool] = mapped_column(Boolean)
    support_score: Mapped[float] = mapped_column(Float)

    document: Mapped[Document] = relationship()

    @property
    def document_title(self) -> str:
        return self.document.title


# --- Generated material -----------------------------------------------------------------------


class GeneratedMixin(UUIDMixin, CreatedMixin):
    """Fields shared by everything a background job writes for a user."""

    title: Mapped[str] = mapped_column(String(255))
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), default=JobStatus.QUEUED)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)


class StudyPack(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "study_packs"

    user_id: Mapped[uuid.UUID] = _user_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    difficulty: Mapped[Difficulty] = mapped_column(_enum(Difficulty))

    document: Mapped[Document] = relationship()
    summaries: Mapped[list["Summary"]] = relationship(passive_deletes=True)
    quizzes: Mapped[list["Quiz"]] = relationship(passive_deletes=True)
    decks: Mapped[list["FlashcardDeck"]] = relationship(passive_deletes=True)


def _pack_fk() -> Mapped[uuid.UUID | None]:
    return mapped_column(ForeignKey("study_packs.id", ondelete="CASCADE"), index=True)


class Summary(GeneratedMixin, Base):
    __tablename__ = "summaries"

    user_id: Mapped[uuid.UUID] = _user_fk()
    pack_id: Mapped[uuid.UUID | None] = _pack_fk()
    kind: Mapped[str] = mapped_column(String(30))
    length: Mapped[str] = mapped_column(String(10), default="medium")
    language: Mapped[str] = mapped_column(String(20), default="English")
    focus: Mapped[str | None] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text, default="")
    # Written once with the content and only read back whole, so a document column fits.
    citations: Mapped[list[dict]] = mapped_column(JSONB, default=list)

    documents: Mapped[list[Document]] = relationship(secondary=summary_documents, order_by=Document.title)


class Quiz(GeneratedMixin, Base):
    __tablename__ = "quizzes"

    user_id: Mapped[uuid.UUID] = _user_fk()
    pack_id: Mapped[uuid.UUID | None] = _pack_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[QuizKind] = mapped_column(_enum(QuizKind))
    difficulty: Mapped[Difficulty] = mapped_column(_enum(Difficulty))
    section: Mapped[str | None] = mapped_column(String(200))
    requested_count: Mapped[int] = mapped_column(Integer)

    document: Mapped[Document] = relationship()
    questions: Mapped[list["QuizQuestion"]] = relationship(
        order_by="QuizQuestion.position", passive_deletes=True
    )
    attempts: Mapped[list["QuizAttempt"]] = relationship(
        order_by="QuizAttempt.created_at", passive_deletes=True
    )

    @property
    def question_count(self) -> int:
        return len(self.questions)

    @property
    def attempt_count(self) -> int:
        return len(self.attempts)

    @property
    def best_score(self) -> int | None:
        """Best result as a percentage."""
        return max((round(100 * a.score / a.total) for a in self.attempts if a.total), default=None)


class SourceMixin:
    """Where a generated item came from in its document."""

    source_position: Mapped[int] = mapped_column(Integer)
    source_page_number: Mapped[int | None] = mapped_column(Integer)
    source_label: Mapped[str] = mapped_column(String(200))
    source_quote: Mapped[str] = mapped_column(Text)


class QuizQuestion(UUIDMixin, SourceMixin, Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (
        UniqueConstraint("quiz_id", "position", name="uq_quiz_questions_position"),
        CheckConstraint(
            "(options IS NULL) = (correct_index IS NULL)", name="ck_quiz_questions_options_have_answer"
        ),
    )

    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    correct_index: Mapped[int | None] = mapped_column(Integer)
    # The model answer for an open question, or the explanation for a multiple-choice one.
    answer: Mapped[str] = mapped_column(Text)


class QuizAttempt(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "quiz_attempts"

    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = _user_fk()
    # Chosen option index per question id; unanswered questions are absent.
    answers: Mapped[dict[str, int]] = mapped_column(JSONB)
    score: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)


class FlashcardDeck(GeneratedMixin, Base):
    __tablename__ = "flashcard_decks"

    user_id: Mapped[uuid.UUID] = _user_fk()
    pack_id: Mapped[uuid.UUID | None] = _pack_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    difficulty: Mapped[Difficulty] = mapped_column(_enum(Difficulty))
    section: Mapped[str | None] = mapped_column(String(200))
    requested_count: Mapped[int] = mapped_column(Integer)

    document: Mapped[Document] = relationship()
    cards: Mapped[list["Flashcard"]] = relationship(order_by="Flashcard.position", passive_deletes=True)

    @property
    def card_count(self) -> int:
        return len(self.cards)

    @property
    def due_count(self) -> int:
        return sum(card.due_at <= utcnow() for card in self.cards)

    @property
    def mastered_count(self) -> int:
        return sum(card.box >= MASTERED_BOX for card in self.cards)


class Flashcard(UUIDMixin, SourceMixin, Base):
    __tablename__ = "flashcards"

    deck_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("flashcard_decks.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    # Leitner box 0-5: a correct recall moves the card up and pushes its next review further out.
    box: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    review_count: Mapped[int] = mapped_column(Integer, default=0)


# --- Activity and usage -----------------------------------------------------------------------


class Activity(UUIDMixin, CreatedMixin, Base):
    __tablename__ = "activities"
    __table_args__ = (Index("ix_activities_user_created", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(255))
    link: Mapped[str | None] = mapped_column(String(255))


class UsageRecord(UUIDMixin, CreatedMixin, Base):
    """One AI provider call, including failed ones."""

    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_records_user_created", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    operation: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
