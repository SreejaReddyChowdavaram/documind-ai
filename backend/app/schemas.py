"""Request and response shapes. The frontend's TypeScript types are generated from these."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.db.models import (
    AnswerOutcome,
    ConversationScope,
    Difficulty,
    DocumentStatus,
    JobStatus,
    MessageRole,
    QuizKind,
    ScanStatus,
)

T = TypeVar("T")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=40)]
Language = Literal[
    "auto", "English", "Hindi", "Telugu", "Tamil", "Kannada", "Malayalam", "Bengali", "Marathi", "Gujarati"
]
SummaryKind = Literal[
    "short", "detailed", "chapters", "bullets", "concepts", "definitions", "executive", "academic",
    "revision", "explanation", "combined", "compare", "common", "differences", "conflicts",
]  # fmt: skip


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class MessageResponse(BaseModel):
    message: str


# --- Accounts ---------------------------------------------------------------------------------


class RegisterIn(BaseModel):
    name: Name
    email: EmailStr
    password: Password


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    code: str | None = Field(default=None, max_length=20, description="Two-factor or recovery code")


class EmailIn(BaseModel):
    email: EmailStr


class EmailTokenIn(BaseModel):
    token: str = Field(max_length=200)


class ResetPasswordIn(BaseModel):
    token: str = Field(max_length=200)
    password: Password


class UserOut(Out):
    id: uuid.UUID
    name: str
    email: str
    answer_language: str
    email_verified: bool
    two_factor_enabled: bool
    created_at: datetime


class SessionOut(BaseModel):
    access_token: str
    user: UserOut


class PendingOut(BaseModel):
    message: str
    verification_required: Literal[True] = True


class DeviceOut(BaseModel):
    """One place where the account is logged in."""

    id: uuid.UUID
    user_agent: str | None
    started_at: datetime
    last_used_at: datetime
    current: bool


class PasswordIn(BaseModel):
    password: str = Field(max_length=128)


class TwoFactorSetupOut(BaseModel):
    secret: str
    uri: str


class TwoFactorCodeIn(BaseModel):
    code: str = Field(max_length=20)


class TwoFactorConfirmIn(PasswordIn, TwoFactorCodeIn):
    pass


class RecoveryCodesOut(BaseModel):
    codes: list[str]


class TwoFactorOut(BaseModel):
    enabled: bool
    recovery_codes_left: int


class UserUpdateIn(BaseModel):
    name: Name | None = None
    answer_language: Language | None = None


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: Password


class ApiTokenIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class ApiTokenOut(Out):
    id: uuid.UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None


class ApiTokenCreated(ApiTokenOut):
    token: str


# --- Documents --------------------------------------------------------------------------------


class CollectionRef(Out):
    id: uuid.UUID
    name: str


class DocumentOut(Out):
    id: uuid.UUID
    title: str
    original_filename: str
    file_type: str
    size_bytes: int
    status: DocumentStatus
    stage: str | None
    progress: int
    error_message: str | None
    page_count: int | None
    word_count: int | None
    used_ocr: bool
    scan_status: ScanStatus
    tags: list[str]
    collections: list[CollectionRef]
    created_at: datetime
    processed_at: datetime | None


class FileLinkOut(BaseModel):
    url: str | None = Field(description="Null when the file has to be downloaded through the API")


class DocumentUpdateIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] | None = (
        None
    )
    tags: list[Tag] | None = Field(default=None, max_length=20)

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, value: list[str] | None) -> list[str] | None:
        return sorted(set(value)) if value is not None else None


class PageOut(Out):
    position: int
    label: str
    page_number: int | None
    text: str
    ocr: bool


class SearchHit(BaseModel):
    document_id: uuid.UUID
    document_title: str
    position: int
    page_number: int | None
    label: str
    section: str | None
    text: str
    similarity: float


class CollectionIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: str = Field(default="", max_length=500)


class CollectionOut(Out):
    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    document_count: int


class DocumentIdsIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


# --- Chat -------------------------------------------------------------------------------------


class DocumentRef(Out):
    id: uuid.UUID
    title: str
    file_type: str


class CitationOut(Out):
    marker: int
    document_id: uuid.UUID
    document_title: str
    position: int
    page_number: int | None
    label: str
    quote: str
    supported: bool
    support_score: float


class MessageOut(Out):
    id: uuid.UUID
    role: MessageRole
    content: str
    outcome: AnswerOutcome | None
    stopped: bool
    model: str | None
    latency_ms: int | None
    created_at: datetime
    citations: list[CitationOut]


class ConversationIn(BaseModel):
    """Leave `document_ids` empty to ask across the whole library."""

    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    title: str = Field(default="New conversation", max_length=200)


class ConversationUpdateIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = (
        None
    )
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class ConversationOut(Out):
    id: uuid.UUID
    title: str
    scope: ConversationScope
    documents: list[DocumentRef]
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class QuestionIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class AskIn(QuestionIn):
    """A single question without a stored conversation, for API and MCP clients."""

    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


# --- Generated material -----------------------------------------------------------------------


class GeneratedOut(Out):
    id: uuid.UUID
    title: str
    status: JobStatus
    progress: int
    error_message: str | None
    created_at: datetime


class SummaryIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=8)
    kind: SummaryKind = "short"
    length: Literal["short", "medium", "long"] = "medium"
    language: Language = "English"
    focus: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class SummaryOut(GeneratedOut):
    kind: str
    length: str
    language: str
    focus: str | None
    pack_id: uuid.UUID | None
    documents: list[DocumentRef]


class SummaryDetail(SummaryOut):
    content: str
    citations: list[CitationOut]


class StudyIn(BaseModel):
    document_id: uuid.UUID
    difficulty: Difficulty = Difficulty.INTERMEDIATE
    count: int = Field(default=10, ge=1, le=30)
    section: str | None = Field(default=None, max_length=200)


class QuizIn(StudyIn):
    kind: QuizKind = QuizKind.MCQ


class SourceOut(Out):
    source_position: int
    source_page_number: int | None
    source_label: str
    source_quote: str


class AttemptOut(Out):
    id: uuid.UUID
    answers: dict[str, int]
    score: int
    total: int
    created_at: datetime


class QuestionOut(Out):
    """Answers stay hidden for multiple choice until the quiz has been submitted."""

    id: uuid.UUID
    question: str
    options: list[str] | None


class QuestionWithAnswer(QuestionOut, SourceOut):
    correct_index: int | None
    answer: str


class QuizOut(GeneratedOut):
    kind: QuizKind
    difficulty: Difficulty
    section: str | None
    document: DocumentRef
    question_count: int
    best_score: int | None
    attempt_count: int
    pack_id: uuid.UUID | None


class QuizDetail(QuizOut):
    # Open questions include their model answers; multiple-choice ones do not.
    questions: list[QuestionWithAnswer | QuestionOut]
    attempts: list[AttemptOut]


class AttemptIn(BaseModel):
    answers: dict[uuid.UUID, int]


class AttemptResult(AttemptOut):
    questions: list[QuestionWithAnswer]


class DeckOut(GeneratedOut):
    difficulty: Difficulty
    section: str | None
    document: DocumentRef
    card_count: int
    due_count: int
    mastered_count: int
    pack_id: uuid.UUID | None


class CardOut(SourceOut):
    id: uuid.UUID
    front: str
    back: str
    box: int
    due_at: datetime
    review_count: int


class DeckDetail(DeckOut):
    cards: list[CardOut]


class ReviewIn(BaseModel):
    knew_it: bool


class PackIn(BaseModel):
    document_id: uuid.UUID
    difficulty: Difficulty = Difficulty.INTERMEDIATE


class PackOut(Out):
    id: uuid.UUID
    difficulty: Difficulty
    created_at: datetime
    document: DocumentRef
    summaries: list[SummaryOut]
    quizzes: list[QuizOut]
    decks: list[DeckOut]


class StudyProgress(BaseModel):
    quizzes_completed: int
    average_score: float | None
    cards_reviewed: int
    cards_mastered: int
    cards_due: int
    recent_scores: list["ScorePoint"]


class ScorePoint(BaseModel):
    quiz_title: str
    percent: int
    created_at: datetime


# --- Analytics and usage ----------------------------------------------------------------------


class ActivityOut(Out):
    id: uuid.UUID
    action: str
    subject: str
    link: str | None
    created_at: datetime


class DashboardOut(BaseModel):
    documents_total: int
    documents_ready: int
    documents_processing: int
    documents_failed: int
    conversations_total: int
    questions_total: int
    summaries_total: int
    storage_bytes: int
    storage_limit_bytes: int
    recent_documents: list[DocumentOut]
    recent_activity: list[ActivityOut]


class DayCount(BaseModel):
    day: date
    count: int


class TypeStat(BaseModel):
    file_type: str
    count: int
    bytes: int


class TopDocument(BaseModel):
    id: uuid.UUID
    title: str
    citations: int


class OutcomeCounts(BaseModel):
    answered: int
    not_found: int
    unverified: int


class AnalyticsOut(BaseModel):
    days: int
    uploads: list[DayCount]
    questions: list[DayCount]
    documents_by_status: dict[str, int]
    file_types: list[TypeStat]
    top_documents: list[TopDocument]
    outcomes: OutcomeCounts
    average_answer_seconds: float | None
    supported_citation_rate: float | None


class OperationUsage(BaseModel):
    operation: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    average_latency_ms: int


class DayTokens(BaseModel):
    day: date
    tokens: int


class UsageOut(BaseModel):
    days: int
    tokens_today: int
    daily_token_limit: int
    uploads_today: int
    daily_upload_limit: int
    storage_bytes: int
    storage_limit_bytes: int
    cost_usd: float
    daily: list[DayTokens]
    operations: list[OperationUsage]


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    queue: bool


class AppInfoOut(BaseModel):
    llm_provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    is_mock: bool
    ocr_available: bool
    max_upload_mb: int
    password_reset_available: bool
    email_verification_required: bool
