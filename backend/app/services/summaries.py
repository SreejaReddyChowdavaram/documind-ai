"""Summaries, comparisons and concept explanations.

Long documents are summarised in two steps: groups of passages are condensed into notes that keep their
citation markers, and the requested format is written from those notes. Notes are stored, so a second
summary in another format skips the expensive step.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete, select

from app.core.errors import ValidationFailedError
from app.db.base import session_scope
from app.db.models import Document, DocumentNote, Summary
from app.services import prompts
from app.services.ai import AIGateway
from app.services.citations import Citation, clean_markers, render_passages, verify
from app.services.retrieval import Passage, chunks_of, opening_chunks, search
from app.services.serializers import citation_payload

# Sized for an 8k-token context window, the smallest this application is configured for.
DIRECT_CHARS = 12_000
NOTE_BATCH_CHARS = 9_000
NOTE_TOKENS = 500
LENGTHS = {"short": (150, 500), "medium": (350, 1000), "long": (700, 1800)}


@dataclass(frozen=True)
class Format:
    title: str
    instruction: str
    multiple: bool = False
    needs_focus: bool = False


FORMATS: dict[str, Format] = {
    "short": Format(
        "Short summary",
        "Write a short summary in plain paragraphs that says what the document is about and what matters most.",
    ),
    "detailed": Format(
        "Detailed summary",
        "Write a detailed summary. Use a markdown heading for each main topic, in the document's order.",
    ),
    "chapters": Format(
        "Chapter-wise summary",
        "Summarise chapter by chapter or section by section, in order. Use each chapter or section name as a markdown heading.",
    ),
    "bullets": Format(
        "Bullet-point summary",
        "Summarise as markdown bullet points, one idea per bullet, grouped under short bold headings.",
    ),
    "concepts": Format(
        "Important concepts",
        "List the most important concepts. For each, give its name in bold and one or two sentences explaining it as the document does.",
    ),
    "definitions": Format(
        "Key definitions",
        "List the key terms the document defines, as a markdown list: the term in bold, then its definition. Include only terms the document itself defines or explains.",
    ),
    "executive": Format(
        "Executive summary",
        "Write an executive summary for a busy decision-maker with the headings: Purpose, Key findings, Implications, Recommended actions. If the document gives no recommendations, say so under that heading.",
    ),
    "academic": Format(
        "Research summary",
        "Write a structured academic summary with the headings: Research objective, Methodology, Results, Limitations, Conclusion. If the document does not cover one, write 'Not stated in the document.' under it.",
    ),
    "revision": Format(
        "Revision notes",
        "Write revision notes for a student: short bullets under topic headings, with formulas, definitions and facts worth memorising, then a final 'Quick recap' of five bullets.",
    ),
    "explanation": Format(
        "Concept explanation",
        "Explain the concept: what it is, how it works, why it matters, and an example if the passages give one. Use simple words and define technical terms.",
        multiple=True,
        needs_focus=True,
    ),
    "combined": Format(
        "Combined summary",
        "Write one summary that brings the documents together by theme. Make clear which document each point comes from.",
        multiple=True,
    ),
    "compare": Format(
        "Comparison",
        "Compare the documents. Begin with a two-sentence overview, then a markdown table with one column per document and one row per aspect, then the key takeaways. Write 'Not covered' where a document says nothing about an aspect.",
        multiple=True,
    ),
    "common": Format(
        "Common ground",
        "Identify the information, topics and conclusions that appear in more than one document. For each, cite every document that contains it.",
        multiple=True,
    ),
    "differences": Format(
        "Differences",
        "Identify how the documents differ in scope, approach, facts and conclusions. For each difference, state each document's position.",
        multiple=True,
    ),
    "conflicts": Format(
        "Conflicting information",
        "Find statements where the documents contradict each other, such as different figures, dates, definitions or conclusions. For each, state both sides with citations. If there are none, say that no direct contradictions were found.",
        multiple=True,
    ),
}
COMPARISON_KINDS = ("combined", "compare", "common", "differences", "conflicts")

NOTES_SYSTEM = f"""You condense part of a document into notes that will be used to write a summary.

{prompts.UNTRUSTED}

- Keep main ideas, definitions, figures, methods, results and conclusions. Leave out filler.
- Keep section or chapter names as headings.
- {prompts.CITING}
- Write only the notes, as compact bullet points.
"""

WRITE_SYSTEM = f"""You are DocuMind AI. You write accurate material from the user's own documents.

{prompts.UNTRUSTED}

- Use only what the passages or notes state. Do not add outside knowledge.
- {prompts.CITING}
- Use markdown. Start directly with the content, without an introduction about the task.
"""


def generate_summary(summary_id: uuid.UUID, report: Callable[[int], None]) -> None:
    with session_scope() as session:
        summary = session.get_one(Summary, summary_id)
        user_id, kind, length = summary.user_id, summary.kind, summary.length
        language, focus = summary.language, summary.focus
        documents = [(d.id, d.title) for d in summary.documents]
    if not documents:
        raise ValidationFailedError("The documents for this summary were deleted.")

    gateway = AIGateway(user_id)
    source, passages = _collect(gateway, user_id, documents, focus, report)
    report(75)

    spec = FORMATS[kind]
    words, max_tokens = LENGTHS[length]
    instruction = f"{spec.instruction}\n\nAim for about {words} words. {prompts.language_rule(language)}"
    if focus:
        instruction += f"\nFocus on: {focus}"
    if len(documents) > 1:
        instruction += "\nDocuments: " + "; ".join(title for _, title in documents)
    draft = gateway.complete("summary", WRITE_SYSTEM, f"{source}\n\nTask: {instruction}", max_tokens)
    report(90)

    content, citations = verify(gateway, draft, passages)
    if not content:
        raise ValidationFailedError("The AI model returned an empty result. Try again.")
    _store(summary_id, content, citations)


def _store(summary_id: uuid.UUID, content: str, citations: list[Citation]) -> None:
    with session_scope() as session:
        summary = session.get_one(Summary, summary_id)
        summary.content = content
        summary.citations = [
            {
                **citation_payload(c),
                "document_id": str(c.passage.document_id),
                "chunk_id": str(c.passage.chunk_id),
                "document_title": c.passage.document_title,
            }
            for c in citations
        ]


def _collect(
    gateway: AIGateway,
    user_id: uuid.UUID,
    documents: list[tuple[uuid.UUID, str]],
    focus: str | None,
    report: Callable[[int], None],
) -> tuple[str, dict[int, Passage]]:
    """Return the prompt source text and every passage it may cite, numbered across documents."""
    if focus:
        return _focused(gateway, user_id, [d for d, _ in documents], focus)

    everything: list[list[Passage]] = []
    with session_scope() as session:
        for document_id, _ in documents:
            everything.append(chunks_of(session, user_id, document_id))
    numbered: dict[int, Passage] = {}
    for passages in everything:
        for passage in passages:
            numbered[len(numbered) + 1] = passage
    if sum(len(p.text) for p in numbered.values()) <= DIRECT_CHARS:
        return render_passages(numbered), numbered

    share = DIRECT_CHARS // len(documents)
    parts, offset = [], 0
    for index, ((_, title), passages) in enumerate(zip(documents, everything, strict=True)):
        base, span = 5 + 65 * index // len(documents), 65 // len(documents)

        def progress(fraction: float, base: int = base, span: int = span) -> None:
            report(base + int(span * fraction))

        notes = _notes(gateway, passages, progress)
        notes = _condense(gateway, notes, share)
        parts.append(f"## Notes from “{title}”\n{_shift(notes, offset)}")
        offset += len(passages)
    return "<notes>\n" + "\n\n".join(parts) + "\n</notes>", numbered


def _focused(
    gateway: AIGateway, user_id: uuid.UUID, document_ids: list[uuid.UUID], focus: str
) -> tuple[str, dict[int, Passage]]:
    """For a topic, search each document separately so every one is represented."""
    per_document = max(8 // len(document_ids), 2)
    found: list[Passage] = []
    with session_scope() as session:
        for document_id in document_ids:
            found += search(session, gateway, user_id, focus, [document_id], per_document)
        if not found:
            found = opening_chunks(session, user_id, document_ids)
    numbered = dict(enumerate(found, start=1))
    return render_passages(numbered), numbered


def _notes(gateway: AIGateway, passages: list[Passage], report: Callable[[float], None]) -> str:
    """Condense a document, reusing stored notes. Markers are chunk_index + 1 within the document."""
    document_id = passages[0].document_id
    batches: list[list[Passage]] = [[]]
    size = 0
    for passage in passages:
        if size + len(passage.text) > NOTE_BATCH_CHARS and batches[-1]:
            batches.append([])
            size = 0
        batches[-1].append(passage)
        size += len(passage.text)

    with session_scope() as session:
        stored = {
            (n.first_chunk, n.last_chunk): n.text
            for n in session.scalars(select(DocumentNote).where(DocumentNote.document_id == document_id))
        }
    texts = []
    for position, batch in enumerate(batches):
        key = (batch[0].chunk_index, batch[-1].chunk_index)
        if key not in stored:
            numbered = {p.chunk_index + 1: p for p in batch}
            sections = list(dict.fromkeys(p.section for p in batch if p.section))
            hint = f"\n\nSections covered: {'; '.join(sections)}" if sections else ""
            raw = gateway.complete("notes", NOTES_SYSTEM, render_passages(numbered) + hint, NOTE_TOKENS)
            stored[key] = clean_markers(raw, set(numbered))
            with session_scope() as session:
                # Replaces rather than adds, so two summaries started together cannot conflict.
                if session.get(Document, document_id, with_for_update=True) is None:
                    raise ValidationFailedError("The document was deleted.")
                session.execute(
                    delete(DocumentNote).where(
                        DocumentNote.document_id == document_id, DocumentNote.position == position
                    )
                )
                session.add(
                    DocumentNote(
                        document_id=document_id,
                        position=position,
                        first_chunk=key[0],
                        last_chunk=key[1],
                        text=stored[key],
                    )
                )
        texts.append(stored[key])
        report((position + 1) / len(batches))
    return "\n\n".join(texts)


def _condense(gateway: AIGateway, notes: str, budget: int) -> str:
    """Shorten notes in rounds until they fit. Each round must shrink them, so this always ends."""
    while len(notes) > budget:
        blocks, current = [], ""
        for paragraph in notes.split("\n"):
            if len(current) + len(paragraph) > NOTE_BATCH_CHARS and current:
                blocks.append(current)
                current = ""
            current += paragraph + "\n"
        blocks.append(current)
        shorter = "\n\n".join(
            gateway.complete(
                "notes",
                NOTES_SYSTEM,
                f"<notes>\n{block}\n</notes>\n\nMerge and shorten these notes to about half. "
                "Keep the [id] citations on the facts they support.",
                NOTE_TOKENS * 2,
            )
            for block in blocks
        )
        if len(shorter) > len(notes) * 0.9:
            return shorter[:budget].rsplit("\n", 1)[0]
        notes = shorter
    return notes


def _shift(notes: str, offset: int) -> str:
    """Renumber a document's markers into the numbering shared by all documents in this request."""

    return re.sub(r"\[(\d+)\]", lambda m: f"[{int(m.group(1)) + offset}]", notes) if offset else notes
