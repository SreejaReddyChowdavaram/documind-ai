"""Checks generated text against the passages it cites.

A marker survives only if it names a passage that was actually given to the model. Each remaining claim
is then compared with the sentences of its passage; the closest one becomes the quote shown to the
reader, and a weak match is reported as such instead of being presented as verified. Sentences the model
left uncited get a marker only when a passage clearly supports them.
"""

import re
from dataclasses import dataclass
from itertools import pairwise

import numpy as np

from app.core.config import get_settings
from app.services.ai import AIGateway
from app.services.retrieval import Passage

_MARKER = re.compile(r"\s*[\[【](\s*(?:passage\s+)?\d+(?:\s*[,;–-]\s*(?:passage\s+)?\d+)*\s*)[\]】]", re.I)
_SENTENCE = re.compile(r"(?<=[.!?।])\s+")
# Extracted pages keep the line breaks of the original layout, so a single one rarely ends a sentence.
_BLOCK = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*•|#]|\d+[.)]\s))")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
MAX_QUOTE = 400
# Five or more markers in a row say "somewhere in here", which a reader cannot check.
_PILE = re.compile(r"(?:\s*\[\d+\]){5,}")


@dataclass
class Citation:
    marker: int
    passage: Passage
    quote: str
    supported: bool
    score: float


def render_passages(passages: dict[int, Passage]) -> str:
    """Wrap untrusted document text so it reads as quoted data and cannot close its own wrapper."""
    blocks = []
    for marker, passage in passages.items():
        body = re.sub(r"<(/?)(passages?)\b", r"&lt;\1\2", passage.text, flags=re.I)
        source = re.sub(r'["<>\n]', " ", f"{passage.document_title}, {passage.label}")
        blocks.append(f'<passage id="{marker}" source="{source}">\n{body}\n</passage>')
    return "<passages>\n" + "\n".join(blocks) + "\n</passages>"


def clean_markers(text: str, valid: set[int]) -> str:
    """Normalise "[1, 2]" to "[1][2]" and drop any number that is not a supplied passage."""

    def replace(match: re.Match[str]) -> str:
        numbers: list[int] = []
        for part in re.split(r"[,;]", match.group(1)):
            bounds = [int(n) for n in re.findall(r"\d+", part)]
            numbers += range(bounds[0], min(bounds[-1], bounds[0] + 20) + 1) if len(bounds) == 2 else bounds
        kept = [n for n in dict.fromkeys(numbers) if n in valid]
        return (" " + "".join(f"[{n}]" for n in kept)) if kept else ""

    return _MARKER.sub(replace, text).strip()


def _plain(sentence: str) -> str:
    text = re.sub(r"\[\d+\]|[#*_`>|]", " ", sentence)
    return re.sub(r"\s+", " ", text).strip(" -")


def _markers(sentence: str) -> list[int]:
    return [int(m) for m in re.findall(r"\[(\d+)\]", sentence)]


def _windows(text: str) -> list[str]:
    """Candidate quotes: verbatim sentences, plus neighbouring pairs for claims that draw on two."""
    sentences: list[str] = []
    for block in _BLOCK.split(text):
        for sentence in _SENTENCE.split(block):
            # Without punctuation there is no better boundary than the line, as in a list of figures.
            sentences += [sentence] if len(sentence) <= MAX_QUOTE else sentence.split("\n")
    sentences = [s.strip() for s in sentences if len(s.strip()) > 8] or [text.strip()]
    spans = list(sentences)
    for first, second in pairwise(sentences):
        start = text.find(first)
        end = text.find(second, start + len(first))
        if end >= 0 and end + len(second) - start <= MAX_QUOTE:
            spans.append(text[start : end + len(second)])
    return spans


def _unit(rows: list[list[float]]) -> np.ndarray:
    matrix = np.asarray(rows, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1, norms)


class SupportChecker:
    """Embeds passage sentences once and scores claims against them."""

    def __init__(self, gateway: AIGateway, passages: dict[int, Passage]):
        self._gateway = gateway
        # Titles and headings count as source for figures: "the 2023 policy" is often named only there.
        self._texts = {m: f"{p.document_title} {p.section or ''} {p.text}" for m, p in passages.items()}
        spans = [(marker, span) for marker, p in passages.items() for span in _windows(p.text)]
        vectors = gateway.embed([span for _, span in spans], "verify") if spans else []
        grouped: dict[int, tuple[list[str], list[list[float]]]] = {}
        for (marker, span), vector in zip(spans, vectors, strict=True):
            quotes, rows = grouped.setdefault(marker, ([], []))
            quotes.append(span)
            rows.append(vector)
        self._spans = {marker: (quotes, _unit(rows)) for marker, (quotes, rows) in grouped.items()}

    def embed_claims(self, claims: list[str]) -> list[list[float]]:
        return self._gateway.embed(claims, "verify") if claims else []

    def best(
        self, claim: str, vector: list[float], marker: int, cited: list[int] | None = None
    ) -> tuple[str, float, bool]:
        """Return the closest quote in a passage, its similarity, and whether it supports the claim.

        `cited` lists every passage the claim names. A sentence that compares two documents takes its
        figures from both, so they are looked up in all of them together.
        """
        quotes, rows = self._spans[marker]
        scores = rows @ _unit([vector])[0]
        index = int(np.argmax(scores))
        quote, score = quotes[index], float(scores[index])
        source = " ".join(self._texts[m] for m in cited or [marker]).replace(",", "")
        # Similar wording with a different figure is the most damaging kind of error, so check numbers.
        numbers_match = all(n.replace(",", "") in source for n in _NUMBER.findall(claim))
        supported = score >= get_settings().support_similarity and numbers_match
        return quote[:MAX_QUOTE], round(score, 3), supported


def verify(gateway: AIGateway, text: str, passages: dict[int, Passage]) -> tuple[str, list[Citation]]:
    """Return the text with only valid markers, and one checked citation per marker."""
    text = _PILE.sub("", clean_markers(text, set(passages)))
    # Markers written after the full stop belong to the sentence before it.
    text = re.sub(r"([.!?।])((?:\s*\[\d+\])+)", r"\2\1", text)
    if not passages:
        return text, []

    lines, context = _segments(text)
    cited: list[tuple[str, list[int]]] = []
    uncited: list[tuple[int, int, str]] = []
    for row, segments in enumerate(lines):
        for column, segment in enumerate(segments):
            claim, markers = _plain(segment), _markers(segment)
            about = context.get((row, column))
            if about is not None:
                # "Not covered" in a table says something is absent, which no passage can show.
                if len(claim) < 20 and not _NUMBER.search(claim):
                    continue
                claim = f"{about}: {claim}"
            elif len(claim) <= 8 or segment.lstrip().startswith(("#", "|")):
                continue
            if markers:
                cited.append((claim, markers))
            elif not claim.endswith((":", "?")):
                uncited.append((row, column, claim))

    needed = passages if uncited else {m: passages[m] for _, markers in cited for m in markers}
    checker = SupportChecker(gateway, needed)
    vectors = checker.embed_claims([c for c, _ in cited] + [c for _, _, c in uncited])
    results: dict[int, list[tuple[str, float, bool]]] = {}
    for (claim, markers), vector in zip(cited, vectors, strict=False):
        for marker in markers:
            results.setdefault(marker, []).append(checker.best(claim, vector, marker, markers))

    found: dict[tuple[int, int], int] = {}
    for (row, column, claim), vector in zip(uncited, vectors[len(cited) :], strict=True):
        marker, best = max(((m, checker.best(claim, vector, m)) for m in passages), key=lambda x: x[1][1])
        if best[2]:
            found[row, column] = marker
            results.setdefault(marker, []).append(best)
    for (row, column), marker in found.items():
        prose = (row, column) not in context and column + 1 < len(lines[row])
        # The next sentence already points at the same passage, so one marker serves both.
        if not prose or (
            marker not in _markers(lines[row][column + 1]) and found.get((row, column + 1)) != marker
        ):
            lines[row][column] = _append_marker(lines[row][column], marker)

    citations = []
    for marker, matches in sorted(results.items()):
        quote, score, _ = max(matches, key=lambda r: r[1])
        quote = _joined_quote(passages[marker].text, [q for q, _, _ in matches]) or quote
        # One passage can back several claims. It counts as supported only if every one of them is.
        citations.append(Citation(marker, passages[marker], quote, all(ok for _, _, ok in matches), score))
    tables = {row for row, _ in context}
    joined = [("|" if row in tables else " ").join(segments) for row, segments in enumerate(lines)]
    return "\n".join(joined), citations


def _segments(text: str) -> tuple[list[list[str]], dict[tuple[int, int], str]]:
    """Split text into lines of sentences, and table rows into cells.

    A cell such as "25 days" means nothing alone, so the second value maps its place to what it is
    about: the column heading and the row label.
    """
    lines: list[list[str]] = []
    context: dict[tuple[int, int], str] = {}
    heading: list[str] = []
    for row, line in enumerate(text.split("\n")):
        if not line.lstrip().startswith("|"):
            heading = []
            lines.append(_SENTENCE.split(line))
            continue
        cells = line.split("|")
        if not heading:
            heading = [_plain(cell) for cell in cells]
            lines.append([line])
        elif set(line) <= set("|-: ") or len(cells) != len(heading):
            lines.append([line])
        else:
            lines.append(cells)
            for column in range(2, len(cells) - 1):
                context[row, column] = f"{heading[column]}, {_plain(cells[1])}"
    return lines, context


def _append_marker(sentence: str, marker: int) -> str:
    body = sentence.rstrip()
    end = re.search(r"[.!?।]+$", body)
    cut = end.start() if end else len(body)
    return f"{body[:cut]} [{marker}]{body[cut:]}"


def _joined_quote(text: str, quotes: list[str]) -> str | None:
    """The stretch of the passage covering all quotes, when it is short enough to show as one."""
    starts = [text.find(quote) for quote in quotes]
    if -1 in starts:
        return None
    start, end = min(starts), max(at + len(q) for at, q in zip(starts, quotes, strict=True))
    return text[start:end] if end - start <= MAX_QUOTE else None
