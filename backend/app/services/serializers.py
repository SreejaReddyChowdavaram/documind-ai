"""Plain-data views used by both streamed events and stored JSON."""

from typing import Any

from app.db.models import Message
from app.schemas import MessageOut
from app.services.citations import Citation


def citation_payload(citation: Citation) -> dict[str, Any]:
    passage = citation.passage
    return {
        "marker": citation.marker,
        "document_id": passage.document_id,
        "chunk_id": passage.chunk_id,
        "position": passage.position,
        "page_number": passage.page_number,
        "label": passage.label,
        "quote": citation.quote,
        "supported": citation.supported,
        "support_score": citation.score,
    }


def message_payload(message: Message) -> dict[str, Any]:
    return MessageOut.model_validate(message).model_dump(mode="json")
