"""Splits extracted units into passages for search.

A chunk never crosses a unit boundary, so each chunk has exactly one source page and its citation cannot
point at the wrong one. Splits prefer paragraphs, then sentences.
"""

import re
from dataclasses import dataclass

from app.services.extraction import Unit

TARGET_CHARS = 1400
OVERLAP_CHARS = 200
_HEADING = re.compile(r"^(#{1,3})\s+(.+)$")
# Latin punctuation plus the danda used in Hindi and other Indian scripts.
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


@dataclass
class Chunk:
    unit_index: int
    section: str | None
    text: str


def chunk_units(units: list[Unit]) -> list[Chunk]:
    chunks: list[Chunk] = []
    section: str | None = None
    for index, unit in enumerate(units):
        buffer: list[str] = []
        size = 0
        # The section a chunk belongs to is the one in force where the chunk starts.
        buffer_section = section

        def flush(keep_overlap: bool, unit_index: int = index) -> None:
            nonlocal buffer, size, buffer_section
            text = "\n\n".join(buffer).strip()
            if text and not all(_HEADING.match(part) for part in buffer):
                chunks.append(Chunk(unit_index, buffer_section, text))
            tail = _overlap(text) if keep_overlap else ""
            buffer = [tail] if tail else []
            size = len(tail)
            buffer_section = section  # noqa: B023  (only called within this iteration)

        for paragraph in _paragraphs(unit.text):
            heading = _HEADING.match(paragraph)
            if heading:
                # Start a new passage at a heading unless the current one is only headings so far.
                if any(not _HEADING.match(part) for part in buffer):
                    flush(keep_overlap=False)
                section = heading.group(2).strip()[:200]
                buffer_section = section
            for piece in _split_long(paragraph):
                if size + len(piece) > TARGET_CHARS and any(not _HEADING.match(p) for p in buffer):
                    flush(keep_overlap=not piece.startswith("|"))
                buffer.append(piece)
                size += len(piece)
        flush(keep_overlap=False)
    return chunks


def _paragraphs(text: str) -> list[str]:
    result = []
    for block in re.split(r"\n\s*\n", text):
        lines: list[str] = []
        for line in block.split("\n"):
            if _HEADING.match(line):
                if lines:
                    result.append("\n".join(lines))
                    lines = []
                result.append(line)
            else:
                lines.append(line)
        if lines and "\n".join(lines).strip():
            result.append("\n".join(lines))
    return result


def _split_long(paragraph: str) -> list[str]:
    if len(paragraph) <= TARGET_CHARS:
        return [paragraph]
    if paragraph.startswith("|"):
        return _split_table(paragraph)
    pieces, current = [], ""
    for sentence in _SENTENCE_END.split(paragraph):
        # A "sentence" longer than a whole chunk has no punctuation to split on, so cut at spaces.
        while len(sentence) > TARGET_CHARS:
            cut = sentence.rfind(" ", 0, TARGET_CHARS)
            cut = cut if cut > TARGET_CHARS // 2 else TARGET_CHARS
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if current and len(current) + len(sentence) > TARGET_CHARS:
            pieces.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    return [*pieces, current] if current else pieces


def _split_table(table: str) -> list[str]:
    """Repeat the header on every part so column meaning is not lost."""
    lines = table.split("\n")
    header, rows = lines[:2], lines[2:]
    pieces, current = [], list(header)
    for row in rows:
        if len("\n".join(current)) + len(row) > TARGET_CHARS and len(current) > 2:
            pieces.append("\n".join(current))
            current = list(header)
        current.append(row)
    return [*pieces, "\n".join(current)]


def _overlap(text: str) -> str:
    """The last sentence or two, so an idea split across chunks can be found from either."""
    if "\n|" in text or text.startswith("|"):
        return ""
    tail = text[-OVERLAP_CHARS:]
    parts = _SENTENCE_END.split(tail)
    return " ".join(parts[1:]).strip() if len(parts) > 1 else ""
