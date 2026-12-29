import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, PagingDep, Reader, SessionDep, limit_ai
from app.core.config import get_settings
from app.core.errors import PayloadTooLargeError
from app.core.rate_limit import hit
from app.db.models import Document, DocumentStatus
from app.schemas import DocumentOut, DocumentUpdateIn, FileLinkOut, Page, PageOut, SearchHit
from app.services import documents, retrieval
from app.services.ai import AIGateway
from app.services.documents import Sort
from app.services.file_types import MIME_TYPES
from app.services.storage import content_disposition, get_storage

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("")
def list_documents(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    search: Annotated[str | None, Query(max_length=200)] = None,
    status: DocumentStatus | None = None,
    file_type: Annotated[str | None, Query(max_length=10)] = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
    collection_id: uuid.UUID | None = None,
    sort: Sort = "newest",
) -> Page[DocumentOut]:
    items, total = documents.list_documents(
        session, user.id, search=search, status=status, file_type=file_type, tag=tag,
        collection_id=collection_id, sort=sort, limit=paging.limit, offset=paging.offset,
    )  # fmt: skip
    return Page(
        items=[DocumentOut.model_validate(d) for d in items],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


def check_upload_size(request: Request) -> None:
    """Refuse an oversized body from its header, before the form parser writes it to disk."""
    limit = get_settings().max_upload_mb
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > (limit + 1) * 1024 * 1024:
        raise PayloadTooLargeError(f"This file is larger than the {limit} MB limit.")


@router.post(
    "/upload",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DocumentOut,
    dependencies=[Depends(check_upload_size)],
)
def upload(user: CurrentUser, session: SessionDep, file: Annotated[UploadFile, File()]) -> Document:
    """Store one file and queue it for processing. Poll the document for its status."""
    hit(f"upload:{user.id}", 60, 60)
    return documents.upload(session, user.id, file.filename or "", file.file, file.content_type)


@router.get("/tags")
def tags(user: CurrentUser, session: SessionDep) -> list[str]:
    return documents.list_tags(session, user.id)


@router.get("/search", dependencies=[Depends(limit_ai)])
def search(
    user: Reader,
    session: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    document_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> list[SearchHit]:
    """Find passages by meaning and keywords, without generating an answer."""
    ids = (
        [d.id for d in documents.get_ready_documents(session, user.id, document_id)] if document_id else None
    )
    hits = retrieval.search(session, AIGateway(user.id, urgent=True), user.id, q, ids, limit)
    minimum = get_settings().min_similarity
    return [
        SearchHit(**{f: getattr(h, f) for f in SearchHit.model_fields})
        for h in hits
        if h.similarity >= minimum
    ]


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, user: Reader, session: SessionDep) -> Document:
    return documents.get_document(session, user.id, document_id)


@router.patch("/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: uuid.UUID, data: DocumentUpdateIn, user: CurrentUser, session: SessionDep
) -> Document:
    document = documents.get_document(session, user.id, document_id)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(document, field, value)
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    documents.delete_document(session, user.id, document_id)


@router.post(
    "/{document_id}/reprocess",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DocumentOut,
    tags=["processing"],
)
def reprocess(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Document:
    return documents.reprocess(session, user.id, document_id)


@router.post("/{document_id}/cancel", response_model=DocumentOut, tags=["processing"])
def cancel(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Document:
    """Stop processing. The file stays, so it can be processed again."""
    return documents.cancel(session, user.id, document_id)


@router.get("/{document_id}/pages")
def pages(
    document_id: uuid.UUID,
    user: Reader,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[PageOut]:
    """Extracted text, one entry per page, slide, section or row range."""
    document = documents.get_document(session, user.id, document_id)
    rows, total = documents.list_pages(session, document, limit, offset)
    return Page(items=[PageOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{document_id}/sections")
def sections(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> list[str]:
    return documents.list_sections(session, documents.get_document(session, user.id, document_id))


@router.get("/{document_id}/file-link")
def file_link(
    document_id: uuid.UUID, user: CurrentUser, session: SessionDep, response: Response
) -> FileLinkOut:
    """An address that works for one minute, when files are in S3 and direct downloads are turned on."""
    document = documents.readable(documents.get_document(session, user.id, document_id))
    response.headers["Cache-Control"] = "no-store"
    url = get_storage().link(document.storage_key, document.original_filename, MIME_TYPES[document.file_type])
    return FileLinkOut(url=url)


@router.get("/{document_id}/file", response_class=StreamingResponse)
def download(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> StreamingResponse:
    document = documents.readable(documents.get_document(session, user.id, document_id))
    stream = get_storage().open(document.storage_key)

    def body() -> Iterator[bytes]:
        with stream:
            while block := stream.read(256 * 1024):
                yield block

    return StreamingResponse(
        body(),
        media_type=MIME_TYPES[document.file_type],
        headers={
            "Content-Length": str(document.size_bytes),
            # Uploaded content must never run as a page on this origin.
            "Content-Disposition": content_disposition(document.original_filename),
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
        },
    )
