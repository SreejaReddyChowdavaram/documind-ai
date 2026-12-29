"""Tests run against a real PostgreSQL with pgvector, one database per parallel worker.

AI providers are deterministic mocks (see app/providers/mock.py) and background jobs run inline.
Real models are covered by `python -m evals.run`.
"""

import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator

import psycopg
import pytest
from argon2 import PasswordHasher

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")


def _base_url() -> str:
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    from app.core.config import REPO_ROOT

    match = re.search(r"^DATABASE_URL=(\S+)", (REPO_ROOT / ".env").read_text(encoding="utf8"), re.M)
    assert match, "Set TEST_DATABASE_URL or DATABASE_URL"
    return match.group(1)


SERVER_URL, _, _ = _base_url().rpartition("/")
DATABASE = f"documind_test_{WORKER}"
os.environ.update(
    ENVIRONMENT="test",
    JWT_SECRET="test-only-secret-that-is-long-enough-000000",
    DATABASE_URL=f"{SERVER_URL}/{DATABASE}",
    STORAGE_BACKEND="local",
    STORAGE_DIR=tempfile.mkdtemp(prefix="documind-test-"),
    LLM_PROVIDER="mock",
    EMBEDDING_PROVIDER="mock",
    RERANK_PROVIDER="none",
    # Word-hash vectors score lower than a real model's, so the thresholds differ.
    MIN_SIMILARITY="0.08",
    SUPPORT_SIMILARITY="0.5",
    RATE_LIMIT_ENABLED="false",
    # A database of its own, so tests never touch the limits or queue of a running application.
    REDIS_URL=os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
    SMTP_HOST="",
    # Starting a process per document would triple the time. test_upload_security.py tests the real thing.
    ISOLATE_EXTRACTION="false",
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import security  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.base import get_engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.worker.celery_app import celery_app  # noqa: E402
from tests.files import make_pdf  # noqa: E402

PASSWORD = "correct-horse-battery"
# Same algorithm with little work: the production cost is deliberately slow.
security._hasher = PasswordHasher(time_cost=1, memory_cost=64, parallelism=1)


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    admin = SERVER_URL.replace("+psycopg", "") + "/postgres"
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        connection.execute(f"CREATE DATABASE {DATABASE}")
        # Nothing here must survive a crash, and waiting for each commit to reach disk dominates run time.
        connection.execute(f"ALTER DATABASE {DATABASE} SET synchronous_commit = off")
    # Built by the migrations rather than create_all, so the migrations are tested too.
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    celery_app.conf.update(task_always_eager=True, task_eager_propagates=False)
    yield
    get_engine().dispose()
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")


@pytest.fixture(autouse=True)
def clean_tables(database: None) -> Iterator[None]:
    yield
    with session_scope() as session:
        # Every table cascades from users. For a few rows this is far quicker than TRUNCATE.
        session.execute(text("DELETE FROM users"))
    shutil.rmtree(os.environ["STORAGE_DIR"], ignore_errors=True)


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Override settings for one test."""

    def override(**values: object) -> None:
        for name, value in values.items():
            monkeypatch.setattr(get_settings(), name, value)

    return override


class Client(TestClient):
    """A test client that is logged in as one user."""

    user: dict

    def upload(self, name: str, data: bytes, expect: int = 202) -> dict:
        response = self.post("/api/documents/upload", files={"file": (name, data)})
        assert response.status_code == expect, response.text
        return response.json()

    def ready(self, name: str, data: bytes) -> dict:
        document = self.get(f"/api/documents/{self.upload(name, data)['id']}").json()
        assert document["status"] == "completed", document["error_message"]
        return document

    def ask(self, question: str, document_ids: list[str] | None = None) -> dict:
        response = self.post("/api/chat/ask", json={"question": question, "document_ids": document_ids or []})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def anonymous() -> Iterator[Client]:
    with Client(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def make_user() -> Iterator[Callable[[str], Client]]:
    clients: list[Client] = []

    def make(name: str) -> Client:
        client = Client(app, raise_server_exceptions=False)
        response = client.post(
            "/api/auth/register",
            json={"name": name, "email": f"{name.lower()}@example.com", "password": PASSWORD},
        )
        assert response.status_code == 201, response.text
        client.user = response.json()["user"]
        client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()


@pytest.fixture
def alice(make_user: Callable[[str], Client]) -> Client:
    return make_user("Alice")


@pytest.fixture
def bob(make_user: Callable[[str], Client]) -> Client:
    return make_user("Bob")


ML_PAGES = [
    ("Introduction", "Machine learning is a field of artificial intelligence. Algorithms improve through experience."),
    ("Supervised Learning", "Supervised learning uses labelled training data to map inputs to outputs. "
     "Common tasks are classification and regression."),
    ("Unsupervised Learning", "Unsupervised learning finds hidden structure in unlabelled data. "
     "Clustering groups similar observations together."),
]  # fmt: skip


@pytest.fixture
def ml_pdf() -> bytes:
    return make_pdf(ML_PAGES)
