"""Hybrid search: vector similarity plus keywords, fused by rank and then reranked.

Ownership is enforced inside every query through `user_id`. Callers cannot opt out of it.
"""

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import Select, func, literal, select, text
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError
from app.db.models import Document, DocumentChunk, DocumentPage, DocumentStatus
from app.providers.registry import get_embedder, get_reranker
from app.services.ai import AIGateway

# Standard reciprocal rank fusion constant; it stops one first place from outweighing broad agreement.
RRF_K = 60


@dataclass
class Passage:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    chunk_index: int
    position: int
    page_number: int | None
    label: str
    section: str | None
    text: str
    similarity: float = 0.0
    score: float = 0.0


def _owned_chunks(user_id: uuid.UUID, document_ids: list[uuid.UUID] | None) -> Select:
    query = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.title,
            DocumentChunk.chunk_index,
            DocumentPage.position,
            DocumentPage.page_number,
            DocumentPage.label,
            DocumentChunk.section,
            DocumentChunk.text,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
        .where(
            DocumentChunk.user_id == user_id,
            Document.user_id == user_id,
            Document.status == DocumentStatus.COMPLETED,
        )
    )
    if document_ids is not None:
        query = query.where(DocumentChunk.document_id.in_(document_ids))
    return query


def chunks_of(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, section: str | None = None
) -> list[Passage]:
    query = _owned_chunks(user_id, [document_id]).order_by(DocumentChunk.chunk_index)
    if section:
        query = query.where(DocumentChunk.section == section)
    return [Passage(*row) for row in session.execute(query)]


def opening_chunks(session: Session, user_id: uuid.UUID, document_ids: list[uuid.UUID]) -> list[Passage]:
    query = (
        _owned_chunks(user_id, document_ids).where(DocumentChunk.chunk_index == 0).order_by(Document.title)
    )
    return [Passage(*row) for row in session.execute(query)]


def search(
    session: Session,
    gateway: AIGateway,
    user_id: uuid.UUID,
    query: str,
    document_ids: list[uuid.UUID] | None,
    limit: int,
    *,
    mode: str = "full",
) -> list[Passage]:
    """Return the best passages, most relevant first.

    `mode` exists for the evaluation suite, which compares "vector", "hybrid" and "full".
    """
    if document_ids is not None and not document_ids:
        return []
    embedding = gateway.embed([query], "search")[0]
    candidates = get_settings().retrieval_candidates

    # Without iterative scanning, an HNSW search that filters by owner can come back short: the index
    # returns its nearest rows first and other users' rows are discarded afterwards.
    session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    distance = DocumentChunk.embedding.cosine_distance(embedding)
    # Vectors from two models have the same width but mean different things. Comparing them gives an answer
    # that looks fine and is random.
    model = get_embedder().model
    comparable = _owned_chunks(user_id, document_ids).where(DocumentChunk.embedding_model == model)
    vector_rows = session.execute(
        comparable.add_columns((1 - distance).label("similarity")).order_by(distance).limit(candidates)
    ).all()
    if not vector_rows and session.execute(_owned_chunks(user_id, document_ids).limit(1)).first():
        raise ServiceUnavailableError(
            "Search was changed on this server and your documents are not ready for it yet. "
            "The administrator needs to run: python -m app.reindex",
            code="reindex_needed",
        )
    found = {row[0]: Passage(*row) for row in vector_rows}
    rankings = [[row[0] for row in vector_rows]]

    if mode != "vector":
        # plainto_tsquery joins words with AND, which fails natural questions. Any word may match here;
        # ts_rank_cd then favours passages with more of them, closer together.
        any_word = func.replace(func.plainto_tsquery("english", query).cast(text_type), "&", "|").cast(
            TSQUERY
        )
        keyword_rows = session.execute(
            comparable.add_columns((1 - distance).label("similarity"))
            .where(DocumentChunk.search_vector.op("@@")(any_word))
            .order_by(func.ts_rank_cd(DocumentChunk.search_vector, any_word, literal(1)).desc())
            .limit(candidates)
        ).all()
        for row in keyword_rows:
            found.setdefault(row[0], Passage(*row))
        rankings.append([row[0] for row in keyword_rows])

    passages = _fuse(found, rankings)
    if mode == "full":
        passages = _rerank(query, passages[:candidates], rankings, found)
    return _spread(passages, document_ids, limit)


text_type = DocumentChunk.text.type


def _fuse(found: dict[uuid.UUID, Passage], rankings: list[list[uuid.UUID]]) -> list[Passage]:
    scores: dict[uuid.UUID, float] = defaultdict(float)
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking):
            scores[chunk_id] += 1 / (RRF_K + rank + 1)
    for chunk_id, score in scores.items():
        found[chunk_id].score = score
    return sorted((found[c] for c in scores), key=lambda p: -p.score)


def _rerank(
    query: str, passages: list[Passage], rankings: list[list[uuid.UUID]], found: dict[uuid.UUID, Passage]
) -> list[Passage]:
    reranker = get_reranker()
    # The reranking model reads English. For other scripts its scores are noise, so keep the fused order.
    if reranker is None or not passages or not mostly_latin(query + " ".join(p.text for p in passages[:4])):
        return passages
    scores = reranker.score(query, [f"{p.section or ''}\n{p.text}" for p in passages])
    order = [p.chunk_id for _, p in sorted(zip(scores, passages, strict=True), key=lambda x: -x[0])]
    kept = set(order)
    # Counted twice because it reads the question and passage together, unlike the first two rankings.
    return _fuse(found, [*([c for c in r if c in kept] for r in rankings), order, order])


def mostly_latin(value: str) -> bool:
    letters = re.findall(r"[^\W\d_]", value)
    return not letters or sum(ch < "\u0250" for ch in letters) / len(letters) > 0.7


def _spread(passages: list[Passage], document_ids: list[uuid.UUID] | None, limit: int) -> list[Passage]:
    """When a few documents were chosen, give each a place before filling up by rank.

    Otherwise one long document can crowd out the rest and a comparison sees only one side.
    """
    if document_ids is None or not 1 < len(document_ids) <= limit:
        return passages[:limit]
    best: dict[uuid.UUID, Passage] = {}
    for passage in passages:
        best.setdefault(passage.document_id, passage)
    chosen = {p.chunk_id for p in best.values()}
    for passage in passages:
        if len(chosen) >= limit:
            break
        chosen.add(passage.chunk_id)
    return [p for p in passages if p.chunk_id in chosen]
