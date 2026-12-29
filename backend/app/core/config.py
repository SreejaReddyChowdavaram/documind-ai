"""Application settings, read once from the environment."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The vector column has a fixed width, so changing this requires a migration and re-embedding.
EMBEDDING_DIM = 1024
REPO_ROOT = Path(__file__).resolve().parents[3]
# Set for the process that opens uploaded files, which must not see any secret. See services/isolation.py.
ISOLATED = "DOCUMIND_ISOLATED"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=() if os.environ.get(ISOLATED) else (REPO_ROOT / ".env", ".env"),
        env_ignore_empty=True,
        extra="ignore",
        # An invalid setting must not print the others, which include secrets.
        hide_input_in_errors=True,
    )

    environment: Literal["development", "production", "test"] = "development"
    jwt_secret: str = Field(min_length=32)
    # Encrypts two-factor secrets in the database. Falls back to JWT_SECRET; set it separately so that
    # JWT_SECRET can be replaced without everyone having to set up two-factor again.
    encryption_key: str | None = Field(default=None, min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173"

    database_url: str
    redis_url: str = "redis://localhost:6379/0"

    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: Path = Path("./storage")
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_kms_key_id: str | None = None  # AWS encrypts with its own key when this is not set
    # Only for storage that browsers can reach directly.
    s3_presigned_downloads: bool = False

    llm_provider: Literal["ollama", "anthropic", "openai", "mock"] = "ollama"
    llm_model: str = "qwen3:4b-instruct-2507-q4_K_M"
    ollama_base_url: str = "http://localhost:11434"
    ollama_context_tokens: int = 8192
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    ai_timeout_seconds: float = 180.0
    ai_connect_timeout_seconds: float = 5.0
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    # Answers the model may write at once. Unset means 1 for Ollama and 8 for a hosted provider.
    llm_concurrency: int | None = Field(default=None, ge=1)

    embedding_provider: Literal["ollama", "openai", "mock"] = "ollama"
    embedding_model: str = "bge-m3"
    rerank_provider: Literal["cross-encoder", "none"] = "cross-encoder"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    ocr_provider: Literal["rapidocr", "none"] = "rapidocr"

    llm_input_price_per_mtok: float = 0.0
    llm_output_price_per_mtok: float = 0.0
    embedding_price_per_mtok: float = 0.0

    # Downloaded on first use. The Docker image already contains the reranker.
    model_cache_dir: str = "./models"

    # Cosine thresholds, measured for bge-m3 with `python -m evals.run`. Re-measure for another model.
    min_similarity: float = 0.40  # below this, no passage is considered related to the question
    support_similarity: float = 0.60  # at or above this, a passage sentence supports a claim
    retrieval_candidates: int = 24
    context_chunks: int = 6

    max_upload_mb: int = 50
    max_pages_per_document: int = 1500
    storage_quota_mb: int = 1024
    daily_token_limit: int = 2_000_000
    daily_upload_limit: int = 100
    rate_limit_enabled: bool = True
    max_answers_per_user: int = Field(default=2, ge=1)
    max_jobs_per_user: int = Field(default=2, ge=1)
    document_timeout_minutes: int = Field(default=150, ge=1)
    generation_timeout_minutes: int = Field(default=150, ge=1)

    malware_scanner: Literal["none", "clamav"] = "none"
    clamav_host: str = "localhost"
    clamav_port: int = 3310
    # Reads uploaded files in a separate process without secrets. Turned off only inside tests.
    isolate_extraction: bool = True
    extraction_memory_mb: int = 4096

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    require_email_verification: bool = False

    # Protects /api/metrics. The endpoint does not exist without it.
    metrics_token: str | None = Field(default=None, min_length=16)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def secrets(self) -> list[str]:
        """Values that must never appear in a log."""
        values = (
            self.jwt_secret, self.encryption_key, self.s3_secret_access_key, self.anthropic_api_key,
            self.openai_api_key, self.smtp_password, self.metrics_token,
        )  # fmt: skip
        return [v for v in values if v and len(v) >= 6]

    @property
    def llm_slots(self) -> int:
        return self.llm_concurrency or (1 if self.llm_provider == "ollama" else 8)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def check_consistency(self) -> "Settings":
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND=s3")
        if bool(self.s3_access_key_id) != bool(self.s3_secret_access_key):
            raise ValueError("Set both S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY, or neither to use a role")
        if self.require_email_verification and not self.smtp_host:
            raise ValueError("REQUIRE_EMAIL_VERIFICATION needs SMTP_HOST, or nobody could log in")
        if self.is_production:
            if "mock" in (self.llm_provider, self.embedding_provider):
                raise ValueError("Mock AI providers are for tests and cannot run in production")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must list exact origins in production")
            if self.jwt_secret.startswith("replace-with"):
                raise ValueError("Set JWT_SECRET to a random value in production")
            if not self.isolate_extraction:
                raise ValueError("ISOLATE_EXTRACTION cannot be turned off in production")
            if self.smtp_host and self.smtp_security == "none" and self.smtp_password:
                raise ValueError("SMTP_SECURITY=none would send the mail password unencrypted")
        return self

    def production_gaps(self) -> list[str]:
        """Choices that work but leave a public server weaker than it could be. Logged at startup."""
        checks = {
            "FRONTEND_URL is not https, so browsers will not send the login cookie": not (
                self.frontend_url.startswith("https://")
            ),
            "SMTP_HOST is not set, so passwords cannot be reset": not self.smtp_host,
            "REQUIRE_EMAIL_VERIFICATION is off": not self.require_email_verification,
            "MALWARE_SCANNER is none, so uploads are not scanned": self.malware_scanner == "none",
            "RATE_LIMIT_ENABLED is off": not self.rate_limit_enabled,
            "ENCRYPTION_KEY is not set, so replacing JWT_SECRET would break two-factor login": (
                not self.encryption_key
            ),
        }
        return [message for message, applies in checks.items() if applies]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
