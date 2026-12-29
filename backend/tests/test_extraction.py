from pathlib import Path

import pymupdf
import pytest

from app.services.chunking import TARGET_CHARS, chunk_units
from app.services.extraction import ExtractionError, Unit, extract
from tests import files


def run(tmp_path: Path, kind: str, data: bytes) -> list[Unit]:
    path = tmp_path / f"file.{kind}"
    path.write_bytes(data)
    return extract(path, kind, lambda done, total: None)


def test_pdf_keeps_page_numbers_headings_and_drops_running_headers(tmp_path: Path):
    pages = [(f"Chapter {n}", f"Body text number {n} explains topic {n} in detail.") for n in range(1, 6)]
    units = run(tmp_path, "pdf", files.make_pdf(pages, header="My Textbook 2026", footer=True))
    assert [u.page_number for u in units] == [1, 2, 3, 4, 5]
    assert units[2].text.startswith("# Chapter 3")
    assert not any("My Textbook" in u.text or "Page 3" in u.text for u in units)


def test_pdf_table_becomes_rows_and_columns(tmp_path: Path):
    rows = [["Region", "Revenue"], ["North", "120"], ["South", "95"]]
    units = run(tmp_path, "pdf", files.make_table_pdf(rows))
    assert "| Region | Revenue |" in units[0].text and "| South | 95 |" in units[0].text
    assert units[0].text.count("South") == 1


def test_scanned_pdf_and_image_are_read_with_ocr(tmp_path: Path):
    text = "Photosynthesis converts\nsunlight into energy"
    for kind, data in (("pdf", files.make_scanned_pdf(text)), ("png", files.make_image(text))):
        units = run(tmp_path, kind, data)
        assert (
            units[0].ocr and "photosynthesis" in units[0].text.lower() and "energy" in units[0].text.lower()
        )
    assert units[0].page_number is None


def test_password_protected_pdf_explains_the_problem(tmp_path: Path):
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "secret")
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(ExtractionError, match="password-protected"):
        run(tmp_path, "pdf", data)


def test_docx_uses_section_names_and_never_page_numbers(tmp_path: Path):
    data = files.make_docx(
        [("Leave policy", "Staff get 20 days."), ("Travel", "Book early.")], [["Grade", "Days"], ["A", "25"]]
    )
    units = run(tmp_path, "docx", data)
    assert [u.label for u in units] == ["Leave policy", "Travel"]
    assert all(u.page_number is None for u in units)
    assert "| A | 25 |" in units[1].text


def test_pptx_uses_slide_numbers(tmp_path: Path):
    units = run(tmp_path, "pptx", files.make_pptx([("Goals", "Grow revenue"), ("Risks", "Supply delays")]))
    assert [(u.label, u.page_number) for u in units] == [("Slide 1", 1), ("Slide 2", 2)]
    assert "Supply delays" in units[1].text


def test_xlsx_and_csv_label_real_row_numbers_and_repeat_headers(tmp_path: Path):
    rows = [["Name", "Marks"], *[[f"Student {n}", n] for n in range(1, 61)]]
    units = run(tmp_path, "xlsx", files.make_xlsx({"Results": rows, "Empty": []}))
    assert [u.label for u in units] == ["Sheet “Results”, rows 2–41", "Sheet “Results”, rows 42–61"]
    assert all(u.text.startswith("| Name | Marks |") for u in units)
    csv_units = run(tmp_path, "csv", "Name;Marks\nAsha;91\nRavi;88\n".encode("utf-8-sig"))
    assert csv_units[0].label == "Rows 2–3" and "| Ravi | 88 |" in csv_units[0].text


def test_text_keeps_line_ranges_and_other_scripts(tmp_path: Path):
    lines = ["తెలుగు భాష అందమైనది." for _ in range(400)]
    units = run(tmp_path, "txt", "\n".join(lines).encode())
    assert units[0].label.startswith("Lines 1–") and units[-1].label.endswith("–400")
    assert "తెలుగు భాష" in units[0].text


def test_file_without_text_is_an_error(tmp_path: Path):
    with pytest.raises(ExtractionError, match="No readable text"):
        run(tmp_path, "txt", b"   \n\n  ")


def test_chunks_stay_on_one_page_and_within_size():
    sentence = "This sentence gives one fact about the subject of the page. "
    units = [
        Unit("Page 1", "# Topic\n\n" + sentence * 80, 1),
        Unit("Page 2", "Continues here. " + sentence * 3, 2),
    ]
    chunks = chunk_units(units)
    assert {c.unit_index for c in chunks} == {0, 1}
    assert all(len(c.text) <= TARGET_CHARS + 250 for c in chunks)
    assert all(c.section == "Topic" for c in chunks)
    assert "".join(c.text for c in chunks).count("one fact") >= 83


def test_long_text_without_punctuation_is_still_split():
    assert len(chunk_units([Unit("Lines", "word " * 2000)])) > 5


def test_split_table_repeats_its_header():
    table = "| Name | Marks |\n| --- | --- |\n" + "\n".join(f"| Student {n} | {n} |" for n in range(200))
    chunks = chunk_units([Unit("Rows", table)])
    assert len(chunks) > 1 and all(c.text.startswith("| Name | Marks |") for c in chunks)


def test_heading_starts_a_new_section_mid_page():
    chunks = chunk_units([Unit("Page 1", "# One\n\nFirst part text.\n\n# Two\n\nSecond part text.", 1)])
    assert [(c.section, "Second" in c.text) for c in chunks] == [("One", False), ("Two", True)]
