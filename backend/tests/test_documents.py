import io
import uuid
import zipfile
from pathlib import Path

import pytest
from kombu.exceptions import OperationalError
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.errors import ProviderError
from app.db.base import session_scope
from app.db.models import Document, DocumentChunk, DocumentPage
from app.providers.registry import get_embedder
from app.services.storage import LocalStorage
from app.worker import tasks
from tests.conftest import Client
from tests.files import make_docx, make_pdf


def stored_files() -> list[Path]:
    return [p for p in Path(get_settings().storage_dir).rglob("*") if p.is_file()]


def count(model: type) -> int:
    with session_scope() as session:
        return session.scalar(select(func.count()).select_from(model))


def test_upload_is_processed_into_pages_chunks_and_embeddings(alice: Client, ml_pdf: bytes):
    document = alice.ready("Machine Learning.pdf", ml_pdf)
    assert document["title"] == "Machine Learning"
    assert document["page_count"] == 3 and document["progress"] == 100 and document["used_ocr"] is False
    with session_scope() as session:
        chunks = session.scalars(select(DocumentChunk).order_by(DocumentChunk.chunk_index)).all()
        assert [c.section for c in chunks] == ["Introduction", "Supervised Learning", "Unsupervised Learning"]
        assert [c.page.page_number for c in chunks] == [1, 2, 3]
        assert all(len(c.embedding) == 1024 and str(c.user_id) == alice.user["id"] for c in chunks)
    pages = alice.get(f"/api/documents/{document['id']}/pages").json()
    assert pages["total"] == 3 and "labelled training data" in pages["items"][1]["text"]
    assert alice.get(f"/api/documents/{document['id']}/sections").json()[0] == "Introduction"


def test_original_file_downloads_unchanged_and_cannot_run_as_a_page(alice: Client, ml_pdf: bytes):
    document = alice.ready("notes é.pdf", ml_pdf)
    response = alice.get(f"/api/documents/{document['id']}/file")
    assert response.content == ml_pdf
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in response.headers["content-security-policy"]


@pytest.mark.parametrize(
    ("name", "data", "words"),
    [
        ("virus.exe", b"MZ", "not supported"),
        ("noextension", b"hello", "not supported"),
        ("fake.pdf", b"this is not a pdf", "not a valid PDF"),
        ("fake.png", b"%PDF-1.7", "not a valid PNG"),
        ("fake.docx", b"PK\x03\x04broken", "not a valid DOCX"),
        ("binary.txt", b"abc\x00\x01\x02", "not a valid TXT"),
        ("empty.txt", b"", "empty"),
    ],
)
def test_invalid_files_are_refused_with_a_reason(alice: Client, name: str, data: bytes, words: str):
    error = alice.upload(name, data, expect=422)["error"]
    assert words in error["message"]
    assert count(Document) == 0 and not stored_files()


def test_one_office_format_renamed_as_another_is_refused(alice: Client):
    alice.upload("really-word.xlsx", make_docx([("A", "text")]), expect=422)


def test_zip_bomb_is_refused(alice: Client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.file_types.MAX_UNZIPPED_BYTES", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "0" * 5000)
    assert "unsafe size" in alice.upload("bomb.docx", buffer.getvalue(), expect=422)["error"]["message"]


def test_size_limit_storage_quota_and_daily_limit(alice: Client, settings):
    settings(max_upload_mb=1)
    assert alice.upload("big.txt", b"a" * (1024 * 1024 + 1), expect=413)["error"]["code"] == "file_too_large"
    settings(max_upload_mb=50, storage_quota_mb=0)
    assert alice.upload("a.txt", b"hello world", expect=413)["error"]["code"] == "storage_full"
    settings(storage_quota_mb=10, daily_upload_limit=1)
    alice.upload("a.txt", b"hello world")
    assert alice.upload("b.txt", b"other words", expect=429)["error"]["code"] == "quota_exceeded"


def test_same_file_twice_is_reported_as_duplicate_only_for_the_same_user(
    alice: Client, bob: Client, ml_pdf: bytes
):
    first = alice.upload("one.pdf", ml_pdf)
    error = alice.upload("renamed.pdf", ml_pdf, expect=409)["error"]
    assert error["code"] == "duplicate_document" and error["details"]["document_id"] == first["id"]
    bob.upload("one.pdf", ml_pdf)


def test_path_in_filename_is_dropped(alice: Client):
    document = alice.upload("..\\..\\etc/passwd.txt", b"some harmless text here")
    assert document["original_filename"] == "passwd.txt"
    assert all(str(uuid.UUID(p.stem)) for p in stored_files())


def test_storage_refuses_keys_outside_its_folder(tmp_path: Path):
    storage = LocalStorage(tmp_path / "files")
    for key in ("../secret", "a/../../secret", str(tmp_path / "secret")):
        with pytest.raises(ValueError):
            storage.open(key)


def test_rename_tag_search_filter_and_sort(alice: Client, ml_pdf: bytes):
    first = alice.ready("alpha.pdf", ml_pdf)
    second = alice.ready("100% beta_notes.txt", b"Completely different content about cooking rice.")
    response = alice.patch(
        f"/api/documents/{first['id']}", json={"title": "Zeta", "tags": ["AI", "ai", " Exam "]}
    )
    assert response.json()["title"] == "Zeta" and response.json()["tags"] == ["ai", "exam"]
    assert alice.get("/api/documents/tags").json() == ["ai", "exam"]

    def ids(**params: object) -> list[str]:
        return [d["id"] for d in alice.get("/api/documents", params=params).json()["items"]]

    assert ids(search="zet") == [first["id"]]
    assert ids(search="0% b") == [second["id"]] and ids(search="%") == [second["id"]]
    assert ids(tag="AI") == [first["id"]]
    assert ids(file_type="txt") == [second["id"]]
    assert ids(status="failed") == []
    assert ids(sort="title") == [second["id"], first["id"]]
    assert ids(limit=1, offset=1, sort="oldest") == [second["id"]]
    assert alice.patch(f"/api/documents/{first['id']}", json={"title": "  "}).status_code == 422


def test_delete_removes_rows_vectors_and_the_stored_file(alice: Client, ml_pdf: bytes):
    document = alice.ready("ml.pdf", ml_pdf)
    alice.ask("What is supervised learning?", [document["id"]])
    assert len(stored_files()) == 1
    assert alice.delete(f"/api/documents/{document['id']}").status_code == 204
    assert not stored_files() and count(DocumentChunk) == count(DocumentPage) == 0
    assert alice.get(f"/api/documents/{document['id']}").status_code == 404
    assert alice.ask("What is supervised learning?")["outcome"] == "not_found"


def test_unreadable_file_fails_with_a_helpful_message(alice: Client):
    document = alice.upload("damaged.pdf", b"%PDF-1.7\n" + b"garbage " * 50)
    document = alice.get(f"/api/documents/{document['id']}").json()
    assert document["status"] == "failed" and "re-saving" in document["error_message"]
    response = alice.post("/api/conversations", json={"document_ids": [document["id"]]})
    assert response.json()["error"]["code"] == "document_not_ready"


def test_failed_embedding_can_be_retried(alice: Client, ml_pdf: bytes, monkeypatch: pytest.MonkeyPatch):
    def broken(texts: list[str], usage: object) -> list:
        raise ProviderError("AI is not set up: key missing.", retryable=False)

    with monkeypatch.context() as patch:
        patch.setattr(get_embedder(), "embed", broken)
        document = alice.upload("ml.pdf", ml_pdf)
        failed = alice.get(f"/api/documents/{document['id']}").json()
    assert failed["status"] == "failed" and failed["error_message"] == "AI is not set up: key missing."
    assert count(DocumentChunk) == 0
    alice.post(f"/api/documents/{document['id']}/reprocess")
    assert alice.get(f"/api/documents/{document['id']}").json()["status"] == "completed"


def test_transient_embedding_failure_is_retried_automatically(
    alice: Client, ml_pdf: bytes, monkeypatch: pytest.MonkeyPatch
):
    real, calls = get_embedder().embed, []

    def flaky(texts: list[str], usage: object) -> list:
        calls.append(1)
        if len(calls) == 1:
            raise ProviderError("Busy")
        return real(texts, usage)

    monkeypatch.setattr(get_embedder(), "embed", flaky)
    alice.ready("ml.pdf", ml_pdf)
    assert len(calls) == 2


def test_running_the_same_job_twice_changes_nothing(alice: Client, ml_pdf: bytes):
    document = alice.ready("ml.pdf", ml_pdf)
    before = count(DocumentChunk)
    tasks.process_document.delay(document["id"])
    assert count(DocumentChunk) == before
    assert alice.post(f"/api/documents/{document['id']}/reprocess").status_code == 202
    assert count(DocumentChunk) == before


def test_queue_outage_is_reported_and_recoverable(
    alice: Client, ml_pdf: bytes, monkeypatch: pytest.MonkeyPatch
):
    def down(*args: object) -> None:
        raise OperationalError("redis is down")

    with monkeypatch.context() as patch:
        patch.setattr(tasks.process_document, "delay", down)
        document = alice.upload("ml.pdf", ml_pdf)
    assert document["status"] == "failed" and "unavailable" in document["error_message"]
    alice.post(f"/api/documents/{document['id']}/reprocess")
    assert alice.get(f"/api/documents/{document['id']}").json()["status"] == "completed"


def test_page_limit(alice: Client, settings):
    settings(max_pages_per_document=1)
    document = alice.upload("long.pdf", make_pdf([("A", "one page"), ("B", "two pages")]))
    assert "limit is 1" in alice.get(f"/api/documents/{document['id']}").json()["error_message"]


def test_collections(alice: Client, ml_pdf: bytes):
    document = alice.ready("ml.pdf", ml_pdf)
    collection = alice.post("/api/collections", json={"name": "Semester 5"}).json()
    assert alice.post("/api/collections", json={"name": "Semester 5"}).json()["error"]["code"] == "name_taken"
    url = f"/api/collections/{collection['id']}"
    for _ in range(2):  # adding twice is harmless
        added = alice.post(f"{url}/documents", json={"document_ids": [document["id"]]})
        assert added.json()["document_count"] == 1
    listed = alice.get("/api/documents", params={"collection_id": collection["id"]}).json()["items"]
    assert listed[0]["collections"][0]["name"] == "Semester 5"
    assert alice.put(url, json={"name": "Semester 6"}).json()["name"] == "Semester 6"
    assert alice.delete(f"{url}/documents/{document['id']}").json()["document_count"] == 0
    assert alice.delete(url).status_code == 204
    assert alice.get(f"/api/documents/{document['id']}").status_code == 200
