"""The citation checker on its own, with embeddings that measure shared words."""

import re
import uuid
from typing import Any

import pytest

from app.providers.base import Usage
from app.providers.mock import MockEmbeddings
from app.services.citations import verify
from app.services.retrieval import Passage


class Gateway:
    def embed(self, texts: list[str], operation: str) -> list[list[float]]:
        return MockEmbeddings().embed(texts, Usage())


def passage(text: str, title: str = "Report") -> Passage:
    return Passage(uuid.uuid4(), uuid.uuid4(), title, 0, 1, 1, "Page 1", None, text)


@pytest.fixture
def passages() -> dict[int, Passage]:
    return {
        1: passage("Employees receive 21 days of annual leave. Up to 5\nunused days may be carried over."),
        2: passage("The gasket caused the contamination. It is replaced every 90 days."),
    }


def check(text: str, passages: dict[int, Passage]) -> tuple[str, Any]:
    return verify(Gateway(), text, passages)  # type: ignore[arg-type]


def test_pile_of_markers_is_replaced_by_one_marker_per_supported_sentence() -> None:
    many = {n: passage(f"Topic{n} costs {n}00 euros per year.") for n in range(1, 7)}
    text, citations = check(
        "Topic2 costs 200 euros per year. Topic5 costs 500 euros per year. In short, all is well "
        "[1][2][3][4][5][6].",
        many,
    )
    assert (
        text
        == "Topic2 costs 200 euros per year [2]. Topic5 costs 500 euros per year [5]. In short, all is well."
    )
    assert [c.marker for c in citations] == [2, 5]
    assert all(c.supported for c in citations)


def test_unsupported_sentence_stays_uncited(passages: dict[int, Passage]) -> None:
    text, citations = check("Elephants enjoy long walks near rivers.", passages)
    assert text == "Elephants enjoy long walks near rivers."
    assert citations == []


def test_wrong_figure_is_not_attributed(passages: dict[int, Passage]) -> None:
    text, citations = check("Employees receive 28 days of annual leave.", passages)
    assert "[" not in text
    assert citations == []


def test_sentence_wrapped_over_two_lines_is_quoted_whole(passages: dict[int, Passage]) -> None:
    _, citations = check("Up to 5 unused days may be carried over [1].", passages)
    assert citations[0].quote == "Up to 5\nunused days may be carried over."


def test_quote_covers_every_claim_that_cites_the_passage(passages: dict[int, Passage]) -> None:
    _, citations = check(
        "The gasket caused the contamination [2]. It is replaced every 90 days [2].", passages
    )
    assert citations[0].quote == "The gasket caused the contamination. It is replaced every 90 days."


def test_neighbouring_sentences_from_one_passage_share_a_marker(passages: dict[int, Passage]) -> None:
    text, _ = check("The gasket caused the contamination. It is replaced every 90 days [2].", passages)
    assert len(re.findall(r"\[2\]", text)) == 1


def test_tables_and_headings_keep_their_layout(passages: dict[int, Passage]) -> None:
    source = "## Annual leave\n\n| Employees | receive 21 days of annual leave |\n|---|---|"
    assert check(source, passages)[0] == source


def test_marker_after_full_stop_belongs_to_that_sentence(passages: dict[int, Passage]) -> None:
    text, citations = check("Employees receive 21 days of annual leave. [1]", passages)
    assert text == "Employees receive 21 days of annual leave [1]."
    assert citations[0].supported


def test_each_table_cell_points_at_the_document_in_its_column() -> None:
    policies = {
        1: passage("Annual leave is 21 days per year.", "Policy 2023"),
        2: passage("Annual leave is 25 days per year.", "Policy 2025"),
    }
    rows = "| Topic | Policy 2023 | Policy 2025 |\n|---|---|---|\n"
    text, citations = check(
        rows
        + "| Annual leave | is 21 days per year | is 25 days per year |\n| Parking | Not covered | Not covered |",
        policies,
    )
    assert text == (
        rows
        + "| Annual leave | is 21 days per year [1]| is 25 days per year [2]|\n| Parking | Not covered | Not covered |"
    )
    assert all(c.supported for c in citations)
