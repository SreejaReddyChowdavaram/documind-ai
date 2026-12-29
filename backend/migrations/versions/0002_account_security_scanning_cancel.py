"""account security, malware scanning and cancellation

Only adds columns and tables and widens status checks, so existing rows and sessions stay valid.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None

STATUSES = {"documentstatus": ["documents"], "jobstatus": ["summaries", "quizzes", "flashcard_decks"]}
OLD = {
    "documentstatus": ["uploaded", "queued", "processing", "completed", "failed"],
    "jobstatus": ["queued", "processing", "completed", "failed"],
}


def _set_statuses(extra: list[str]) -> None:
    for name, tables in STATUSES.items():
        for table in tables:
            allowed = ", ".join(f"'{value}'" for value in OLD[name] + extra)
            op.drop_constraint(name, table, type_="check")
            op.create_check_constraint(name, table, f"status IN ({allowed})")


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("totp_secret", sa.String(255)))
    op.add_column("users", sa.Column("totp_enabled_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("totp_last_step", sa.BigInteger()))
    # Accounts made before verification existed keep working when it is switched on.
    op.execute("UPDATE users SET email_verified_at = created_at")

    op.add_column("refresh_tokens", sa.Column("user_agent", sa.String(255)))
    op.add_column("refresh_tokens", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE refresh_tokens SET started_at = created_at")
    op.alter_column("refresh_tokens", "started_at", nullable=False)

    op.create_table(
        "email_verification_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"])
    op.create_index("ix_email_verification_tokens_created_at", "email_verification_tokens", ["created_at"])

    op.create_table(
        "recovery_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_recovery_codes_user_id", "recovery_codes", ["user_id"])
    op.create_index("ix_recovery_codes_created_at", "recovery_codes", ["created_at"])

    scan = sa.Enum(
        "not_scanned", "pending", "clean", "infected",
        name="scanstatus", native_enum=False, create_constraint=True, length=20,
    )
    op.add_column("documents", sa.Column("scan_status", scan, nullable=False, server_default="not_scanned"))
    op.alter_column("documents", "scan_status", server_default=None)
    op.add_column("documents", sa.Column("scan_result", sa.String(255)))
    op.add_column("documents", sa.Column("scanned_at", sa.DateTime(timezone=True)))
    _set_statuses(["cancelled"])


def downgrade() -> None:
    for tables in STATUSES.values():
        for table in tables:
            op.execute(f"UPDATE {table} SET status = 'failed' WHERE status = 'cancelled'")
    _set_statuses([])
    op.drop_constraint("scanstatus", "documents", type_="check")
    for column in ("scan_status", "scan_result", "scanned_at"):
        op.drop_column("documents", column)
    op.drop_table("recovery_codes")
    op.drop_table("email_verification_tokens")
    op.drop_column("refresh_tokens", "started_at")
    op.drop_column("refresh_tokens", "user_agent")
    for column in ("email_verified_at", "totp_secret", "totp_enabled_at", "totp_last_step"):
        op.drop_column("users", column)
