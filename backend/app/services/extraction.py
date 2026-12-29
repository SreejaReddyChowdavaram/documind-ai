"""Turns a stored file into citable units of text.

Every unit records where it really came from. A page number is set only for formats that have pages or
slides; for the rest the label names a section, sheet or line range, so a citation is never invented.
Headings are kept as markdown "#" lines, which the chunker uses to track sections.
"""

import csv
import io
import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import docx
import openpyxl
import pptx
import pymupdf
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph
from PIL import Image
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.core.config import get_settings
from app.providers.registry import get_ocr

logger = logging.getLogger(__name__)

ROWS_PER_UNIT = 40
TEXT_UNIT_CHARS = 3000
# A PDF page with less text than this and an image on it is treated as a scan.
SCAN_TEXT_THRESHOLD = 40
# Share of the page height at the top and bottom where running headers and footers sit.
MARGIN = 0.085
# About 7000 by 7000. A tiny file can claim a picture or page large enough to fill all memory.
MAX_PIXELS = 50_000_000
# Several long novels. Beyond this a file is generated data rather than something to read.
MAX_TEXT_CHARS = 20_000_000
Progress = Callable[[int, int], None]


class ExtractionError(Exception):
    """The file cannot be processed. The message is shown to the user."""


class MarginLine(str):
    """A line found in the top or bottom margin. Only these can be dropped as a header or footer."""


@dataclass
class Unit:
    label: str
    text: str
    page_number: int | None = None
    ocr: bool = False


def extract(path: Path, file_type: str, progress: Progress) -> list[Unit]:
    handlers: dict[str, Callable[[Path, Progress], list[Unit]]] = {
        "pdf": _pdf,
        "docx": _docx,
        "pptx": _pptx,
        "xlsx": _xlsx,
        "csv": _csv,
        "txt": _txt,
        "png": _image,
        "jpg": _image,
    }
    try:
        units = handlers[file_type](path, progress)
    except ExtractionError:
        raise
    except Exception as exc:
        logger.warning("Extraction failed for a %s file", file_type, exc_info=True)
        raise ExtractionError(
            "This file could not be read. It may be damaged. Try opening and re-saving it, then upload again."
        ) from exc

    units = [Unit(u.label, _clean(u.text), u.page_number, u.ocr) for u in units]
    if not any(u.text for u in units):
        if get_ocr() is None and file_type in ("pdf", "png", "jpg"):
            raise ExtractionError("No selectable text was found, and text recognition (OCR) is turned off.")
        raise ExtractionError("No readable text was found in this file.")
    if sum(len(u.text) for u in units) > MAX_TEXT_CHARS:
        raise ExtractionError("This file contains too much text. Split it and upload the parts.")
    return units


def _clean(text: str) -> str:
    # NUL is legal in many formats but rejected by PostgreSQL.
    text = text.replace("\x00", "").replace("\xa0", " ").replace("\u00ad", "")
    text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _markdown_table(rows: list[list[str]]) -> str:
    rows = [[re.sub(r"\s+", " ", cell or "").strip().replace("|", "/") for cell in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if not rows:
        return ""
    # Merged cells and doubled borders are reported as empty columns.
    used = [i for i in range(len(rows[0])) if any(i < len(row) and row[i] for row in rows)]
    rows = [[row[i] if i < len(row) else "" for i in used] for row in rows]
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    lines.insert(1, "|" + " --- |" * len(rows[0]))
    return "\n".join(lines)


# --- PDF --------------------------------------------------------------------------------------


def _pdf(path: Path, progress: Progress) -> list[Unit]:
    with pymupdf.open(path, filetype="pdf") as document:
        if document.needs_pass:
            raise ExtractionError("This PDF is password-protected. Remove the password and upload it again.")
        limit = get_settings().max_pages_per_document
        if document.page_count > limit:
            raise ExtractionError(
                f"This PDF has {document.page_count} pages. The limit is {limit}. Split it and upload the parts."
            )
        body_size = _body_font_size(document)
        pages = []
        for index, page in enumerate(document):
            pages.append(_pdf_page(page, body_size))
            progress(index + 1, document.page_count)
    repeated = _running_lines([lines for lines, _ in pages])
    margins = [
        {line for line in lines if isinstance(line, MarginLine) and _normalise_running(line) in repeated}
        for lines, _ in pages
    ]
    return [
        Unit(
            label=f"Page {number}",
            text="\n".join(line for line in lines if not (isinstance(line, MarginLine) and line in margin)),
            page_number=number,
            ocr=ocr,
        )
        for number, ((lines, ocr), margin) in enumerate(zip(pages, margins, strict=True), start=1)
    ]


def _body_font_size(document: pymupdf.Document) -> float:
    sizes: Counter[float] = Counter()
    step = max(document.page_count // 20, 1)
    for index in range(0, document.page_count, step):
        for block in document[index].get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    sizes[round(span["size"], 1)] += len(span["text"].strip())
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _pdf_page(page: pymupdf.Page, body_size: float) -> tuple[list[str], bool]:
    plain = page.get_text().strip()
    if len(plain) < SCAN_TEXT_THRESHOLD and (page.get_images() or not plain):
        ocr = get_ocr()
        if ocr and (page.get_images() or page.get_drawings()):
            area = page.rect.width * page.rect.height or 1
            zoom = min(200 / 72, (MAX_PIXELS / area) ** 0.5)
            text = ocr.read(page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png"))
            if len(text) > len(plain):
                return text.split("\n"), True

    # Tables are read separately so their cells keep row and column order.
    tables = []
    if page.get_drawings():
        for table in page.find_tables().tables:
            markdown = _markdown_table(table.extract())
            if markdown and table.col_count > 1:
                tables.append((pymupdf.Rect(table.bbox), markdown))

    lines: list[str] = []
    placed: set[int] = set()
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT, sort=True)["blocks"]:
        rect = pymupdf.Rect(block["bbox"])
        centre = pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)
        inside = next((i for i, (box, _) in enumerate(tables) if centre in box), None)
        if inside is not None:
            if inside not in placed:
                placed.add(inside)
                lines += ["", *tables[inside][1].split("\n"), ""]
            continue
        found = _pdf_block_lines(block, body_size)
        if not page.rect.height * MARGIN < centre.y < page.rect.height * (1 - MARGIN):
            found = [MarginLine(line) for line in found]
        lines += [*found, ""]
    for index, (_, markdown) in enumerate(tables):
        if index not in placed:
            lines += ["", *markdown.split("\n"), ""]
    return lines, False


def _pdf_block_lines(block: dict, body_size: float) -> list[str]:
    lines, sizes, bold = [], [], []
    for line in block.get("lines", []):
        text = "".join(span["text"] for span in line["spans"]).strip()
        if text:
            lines.append(text)
            sizes.append(max(span["size"] for span in line["spans"]))
            bold.append(all(span["flags"] & pymupdf.TEXT_FONT_BOLD for span in line["spans"]))
    if not lines:
        return []
    joined = " ".join(lines)
    short = len(joined) <= 120 and len(lines) <= 3 and re.search(r"[^\W\d_]{2}", joined)
    ends_like_sentence = joined.endswith((".", ",", ";", ":")) and not re.match(r"^\d+(\.\d+)*\.?\s", joined)
    larger = min(sizes) >= body_size * 1.15
    if short and not ends_like_sentence and (larger or (all(bold) and len(lines) == 1)):
        return [f"{'#' if min(sizes) >= body_size * 1.5 else '##'} {joined}"]
    return lines


def _normalise_running(line: str) -> str:
    return re.sub(r"\d+", "0", line.lstrip("# ").strip().lower())


def _running_lines(pages: list[list[str]]) -> set[str]:
    """Headers, footers and page numbers: lines in the margin that repeat on most pages."""
    if len(pages) < 4:
        return set()
    counts: Counter[str] = Counter()
    for lines in pages:
        counts.update({_normalise_running(line) for line in lines if isinstance(line, MarginLine)})
    return {line for line, count in counts.items() if count >= len(pages) * 0.6 and len(line) < 120}


# --- Office formats ---------------------------------------------------------------------------


def _docx(path: Path, progress: Progress) -> list[Unit]:
    """Word files have no fixed pages, so each unit is a section under a top-level heading."""
    document = docx.Document(str(path))
    units: list[Unit] = []
    heading = "Start of document"
    lines: list[str] = []
    size = 0
    part = 1

    def flush() -> None:
        nonlocal lines, size
        if any(line.strip() for line in lines):
            units.append(
                Unit(label=heading if part == 1 else f"{heading} (part {part})", text="\n".join(lines))
            )
        lines, size = [], 0

    for item in document.iter_inner_content():
        if isinstance(item, DocxTable):
            text = _markdown_table([[cell.text for cell in row.cells] for row in item.rows])
        elif isinstance(item, Paragraph):
            text = item.text.strip()
            style = (item.style.name or "") if item.style else ""
            level = re.match(r"(?:Heading (\d)|Title)", style)
            if text and level:
                depth = int(level.group(1) or 1)
                if depth <= 2:
                    flush()
                    heading, part = text[:180], 1
                text = f"{'#' * min(depth, 3)} {text}"
            elif text and style.startswith("List"):
                text = f"- {text}"
        if not text:
            continue
        if size > TEXT_UNIT_CHARS:
            flush()
            part += 1
        lines += [text, ""]
        size += len(text)
    flush()
    return units


def _pptx(path: Path, progress: Progress) -> list[Unit]:
    presentation = pptx.Presentation(str(path))
    units = []
    total = len(presentation.slides)
    for number, slide in enumerate(presentation.slides, start=1):
        title = slide.shapes.title
        parts = [f"# {title.text.strip()}"] if title is not None and title.text.strip() else []
        used_ocr = _pptx_shapes(slide.shapes, parts, skip_id=title.shape_id if title is not None else None)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"Speaker notes: {notes}")
        units.append(Unit(f"Slide {number}", "\n\n".join(parts), page_number=number, ocr=used_ocr))
        progress(number, total)
    return units


def _pptx_shapes(shapes: list, parts: list[str], skip_id: int | None) -> bool:
    used_ocr = False
    pictures = []
    for shape in shapes:
        if shape.shape_id == skip_id:
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            used_ocr |= _pptx_shapes(shape.shapes, parts, skip_id)
        elif shape.has_text_frame and shape.text_frame.text.strip():
            parts.append(shape.text_frame.text.strip())
        elif getattr(shape, "has_table", False) and shape.has_table:
            parts.append(_markdown_table([[cell.text for cell in row.cells] for row in shape.table.rows]))
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            pictures.append(shape)
    ocr = get_ocr()
    # Only slides without text are read from their pictures; elsewhere images are mostly decoration.
    if ocr and pictures and not parts:
        for picture in pictures:
            blob = picture.image.blob
            text = ocr.read(blob) if _pixels(blob) <= MAX_PIXELS else ""
            if text:
                parts.append(text)
                used_ocr = True
    return used_ocr


def _xlsx(path: Path, progress: Progress) -> list[Unit]:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        units = []
        for index, sheet in enumerate(workbook.worksheets, start=1):
            rows = [
                (number, ["" if v is None else str(v) for v in row])
                for number, row in enumerate(sheet.iter_rows(values_only=True), start=1)
                if any(v is not None for v in row)
            ]
            units += _row_units(rows, f"Sheet “{sheet.title}”, rows")
            progress(index, len(workbook.worksheets))
        return units
    finally:
        workbook.close()


def _csv(path: Path, progress: Progress) -> list[Unit]:
    text = _decode(path.read_bytes())
    try:
        dialect: type[csv.Dialect] = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [(n, row) for n, row in enumerate(csv.reader(io.StringIO(text), dialect), start=1) if any(row)]
    return _row_units(rows, "Rows")


def _row_units(rows: list[tuple[int, list[str]]], label: str) -> list[Unit]:
    """Repeat the header row in every unit so each one can be understood alone."""
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    if not body:
        return [Unit(f"{label} {header[0]}", _markdown_table([header[1]]))]
    units = []
    for start in range(0, len(body), ROWS_PER_UNIT):
        block = body[start : start + ROWS_PER_UNIT]
        units.append(
            Unit(
                f"{label} {block[0][0]}–{block[-1][0]}", _markdown_table([header[1], *(r for _, r in block)])
            )
        )
    return units


# --- Text and images --------------------------------------------------------------------------


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _txt(path: Path, progress: Progress) -> list[Unit]:
    lines = _decode(path.read_bytes()).splitlines()
    units: list[Unit] = []
    start, size = 0, 0
    for index, line in enumerate(lines):
        size += len(line) + 1
        # Break at a blank line once the unit is big enough, or anywhere if there is none for a long time.
        full = (size >= TEXT_UNIT_CHARS and not line.strip()) or size >= TEXT_UNIT_CHARS * 2
        if full or index == len(lines) - 1:
            units.append(Unit(f"Lines {start + 1}–{index + 1}", "\n".join(lines[start : index + 1])))
            start, size = index + 1, 0
    return units


def _pixels(image: bytes) -> int:
    """Read from the header, without unpacking the picture."""
    with Image.open(io.BytesIO(image)) as opened:
        return opened.width * opened.height


def _image(path: Path, progress: Progress) -> list[Unit]:
    data = path.read_bytes()
    if _pixels(data) > MAX_PIXELS:
        raise ExtractionError("This picture is too large. Make it smaller than 7000 by 7000 pixels.")
    ocr = get_ocr()
    return [Unit("Image", ocr.read(data) if ocr else "", ocr=True)]
