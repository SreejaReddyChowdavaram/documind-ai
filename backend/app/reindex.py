"""Rebuild search vectors after EMBEDDING_PROVIDER or EMBEDDING_MODEL changed: python -m app.reindex

Text is not extracted again. Each batch is committed, so an interrupted run continues where it stopped.
"""

from sqlalchemy import func, select

from app.core.config import EMBEDDING_DIM
from app.db.base import get_session_factory
from app.db.models import DocumentChunk
from app.providers.base import Usage
from app.providers.registry import get_embedder

BATCH = 16


def reindex(show: bool = False) -> int:
    embedder = get_embedder()
    outdated = DocumentChunk.embedding_model != embedder.model
    with get_session_factory()() as session:
        total = session.scalar(select(func.count()).select_from(DocumentChunk).where(outdated)) or 0
        done = 0
        while rows := list(
            session.scalars(select(DocumentChunk).where(outdated).order_by(DocumentChunk.id).limit(BATCH))
        ):
            vectors = embedder.embed([f"{r.section or ''}\n{r.text}".strip() for r in rows], Usage())
            if len(vectors) != len(rows) or any(len(v) != EMBEDDING_DIM for v in vectors):
                raise SystemExit(f"The embedding model must return {EMBEDDING_DIM} numbers per text.")
            for row, vector in zip(rows, vectors, strict=True):
                row.embedding, row.embedding_model = vector, embedder.model
            session.commit()
            done += len(rows)
            if show:
                print(f"{done} of {total} passages", flush=True)
    return done


if __name__ == "__main__":
    print(f"Done. {reindex(show=True)} passages updated.")
