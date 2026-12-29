"""Builds real files of each supported type for tests and the evaluation set."""

import io

import docx
import openpyxl
import pptx
import pymupdf
from PIL import Image, ImageDraw, ImageFont


def make_pdf(pages: list[tuple[str, str]], header: str = "", footer: bool = False) -> bytes:
    document = pymupdf.open()
    for number, (heading, body) in enumerate(pages, start=1):
        page = document.new_page()
        if header:
            page.insert_text((72, 40), header, fontsize=9)
        page.insert_text((72, 90), heading, fontsize=20)
        page.insert_textbox(pymupdf.Rect(72, 120, 520, 760), body, fontsize=11)
        if footer:
            page.insert_text((290, 810), f"Page {number}", fontsize=9)
    return document.tobytes()


def make_table_pdf(rows: list[list[str]]) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 70), "Quarterly results are shown in the table below for every region.", fontsize=11
    )
    width, height = 120, 24
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(
                72 + c * width, 100 + r * height, 72 + (c + 1) * width, 100 + (r + 1) * height
            )
            page.draw_rect(rect)
            page.insert_text((rect.x0 + 6, rect.y0 + 16), cell, fontsize=10)
    return document.tobytes()


def make_image(text: str) -> bytes:
    image = Image.new("RGB", (1100, 90 + 60 * len(text.split("\n"))), "white")
    ImageDraw.Draw(image).multiline_text(
        (50, 40), text, fill="black", font=ImageFont.load_default(36), spacing=20
    )
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def make_scanned_pdf(text: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(pymupdf.Rect(40, 60, 555, 400), stream=make_image(text))
    return document.tobytes()


def make_docx(sections: list[tuple[str, str]], table: list[list[str]] | None = None) -> bytes:
    document = docx.Document()
    for heading, body in sections:
        document.add_heading(heading, level=1)
        document.add_paragraph(body)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                grid.cell(r, c).text = cell
    return _bytes(document)


def make_pptx(slides: list[tuple[str, str]]) -> bytes:
    presentation = pptx.Presentation()
    for title, body in slides:
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    return _bytes(presentation)


def make_xlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    return _bytes(workbook)


def _bytes(document: object) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)  # type: ignore[attr-defined]
    return buffer.getvalue()
