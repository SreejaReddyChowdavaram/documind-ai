import uuid

import pytest
from sqlalchemy import func, select

from app.core.errors import InvalidOutputError, ProviderError
from app.db.base import session_scope
from app.db.models import DocumentNote
from app.providers.registry import get_llm
from app.services import study
from app.services.retrieval import Passage
from tests.conftest import Client
from tests.files import make_pdf


@pytest.fixture
def document(alice: Client, ml_pdf: bytes) -> str:
    return alice.ready("ml.pdf", ml_pdf)["id"]


@pytest.fixture
def long_document(alice: Client) -> str:
    body = "Fact {n} says that system {n} moves data between storage and memory. " * 25
    pages = [(f"Chapter {n}", body.replace("{n}", str(n))) for n in range(1, 21)]
    return alice.ready("long.pdf", make_pdf(pages))["id"]


def summarise(client: Client, *ids: str, **options: object) -> dict:
    response = client.post("/api/summaries", json={"document_ids": list(ids), **options})
    assert response.status_code == 202, response.text
    return client.get(f"/api/summaries/{response.json()['id']}").json()


@pytest.mark.parametrize(
    "kind",
    [
        "short",
        "detailed",
        "chapters",
        "bullets",
        "concepts",
        "definitions",
        "executive",
        "academic",
        "revision",
    ],
)
def test_every_summary_format(alice: Client, document: str, kind: str):
    summary = summarise(alice, document, kind=kind)
    assert summary["status"] == "completed", summary["error_message"]
    assert summary["content"] and summary["citations"][0]["document_id"] == document


def test_long_document_is_summarised_from_reusable_notes(alice: Client, long_document: str, monkeypatch):
    prompts: list[str] = []
    real = get_llm().stream

    def spy(system, messages, max_tokens, usage):
        prompts.append(messages[-1]["content"])
        if "<notes>" not in messages[-1]["content"]:
            yield from real(system, messages, max_tokens, usage)
        else:
            yield "System 3 moves data between storage and memory [3]."

    monkeypatch.setattr(get_llm(), "stream", spy)
    summary = summarise(alice, long_document, kind="detailed")
    assert summary["status"] == "completed", summary["error_message"]
    assert summary["citations"][0]["page_number"] in range(1, 21)
    assert max(len(p) for p in prompts) < 20_000
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(DocumentNote)) > 1
    first = len(prompts)
    summarise(alice, long_document, kind="bullets")
    assert len(prompts) - first < first


def test_comparison_needs_two_documents_and_cites_both(alice: Client, document: str, monkeypatch):
    other = alice.ready("dl.txt", b"Deep learning uses multilayer neural networks trained on labelled data.")[
        "id"
    ]
    error = alice.post("/api/summaries", json={"document_ids": [document], "kind": "compare"})
    assert error.status_code == 422 and "at least two" in error.json()["error"]["message"]
    error = alice.post("/api/summaries", json={"document_ids": [document, other], "kind": "academic"})
    assert error.status_code == 422
    for kind in ("combined", "compare", "common", "differences", "conflicts"):
        result = summarise(alice, document, other, kind=kind, focus="labelled data")
        assert {c["document_id"] for c in result["citations"]} == {document, other}, kind
    assert alice.get("/api/summaries", params={"group": "comparison"}).json()["total"] == 5
    assert alice.get("/api/summaries").json()["total"] == 0


def test_concept_explanation_needs_a_concept(alice: Client, document: str):
    assert (
        alice.post("/api/summaries", json={"document_ids": [document], "kind": "explanation"}).status_code
        == 422
    )
    result = summarise(alice, document, kind="explanation", focus="clustering")
    assert result["title"] == "clustering: ml" and result["citations"][0]["page_number"] == 3


def test_failed_summary_shows_why_and_can_be_retried(alice: Client, document: str, monkeypatch):
    def fail(*args):
        raise ProviderError("The AI service rejected its credentials.", retryable=False)
        yield

    with monkeypatch.context() as patch:
        patch.setattr(get_llm(), "stream", fail)
        summary = summarise(alice, document)
    assert summary["status"] == "failed" and "credentials" in summary["error_message"]
    alice.post(f"/api/summaries/{summary['id']}/retry")
    assert alice.get(f"/api/summaries/{summary['id']}").json()["status"] == "completed"
    assert alice.post(f"/api/summaries/{summary['id']}/retry").status_code == 422


def test_deleting_a_document_removes_what_was_made_from_it(alice: Client, document: str):
    summarise(alice, document)
    alice.post("/api/quizzes", json={"document_id": document, "count": 2})
    alice.post("/api/flashcards", json={"document_id": document, "count": 2})
    alice.delete(f"/api/documents/{document}")
    for path in ("quizzes", "flashcards", "summaries"):
        assert alice.get(f"/api/{path}").json()["total"] == 0, path


GOOD = {
    "question": "What data does supervised learning use?",
    "correct_answer": "Labelled training data",
    "wrong_answers": ["Unlabelled data", "Random noise", "No data"],
    "explanation": "It maps inputs to outputs using labels.",
}


def study_model(monkeypatch, write, invented: str | None = None) -> None:
    """Let `write` play the model that creates items. The checking step rejects items with `invented` in them."""

    def reply(system, messages, schema, max_tokens, usage):
        if schema is not study.Verdicts:
            return write(system, messages, schema, max_tokens, usage)
        lines = messages[-1]["content"].split("Statements to check:\n")[1].splitlines()
        return schema.model_validate(
            {
                "verdicts": [
                    {"number": n, "added": "", "supported": not invented or invented not in line}
                    for n, line in enumerate(lines, start=1)
                ]
            }
        )

    monkeypatch.setattr(get_llm(), "generate_json", reply)


def make_quiz(
    client: Client,
    document: str,
    monkeypatch,
    items: list[dict],
    invented: str | None = None,
    **options: object,
) -> dict:
    def reply(system, messages, schema, max_tokens, usage):
        prompt = messages[-1]["content"]
        source = next(
            i
            for i in range(1, 9)
            if f'id="{i}"' in prompt
            and "labelled training data" in prompt.split(f'id="{i}"')[1].split("</passage>")[0]
        )
        return schema.model_validate({"questions": [{"source": source, **item} for item in items]})

    study_model(monkeypatch, reply, invented)
    created = client.post("/api/quizzes", json={"document_id": document, "count": 4, **options}).json()
    return client.get(f"/api/quizzes/{created['id']}").json()


def test_quiz_hides_answers_until_submitted_then_scores(alice: Client, document: str, monkeypatch):
    quiz = make_quiz(alice, document, monkeypatch, [GOOD])
    assert quiz["status"] == "completed" and quiz["question_count"] == 1
    question = quiz["questions"][0]
    assert sorted(question["options"]) == sorted([GOOD["correct_answer"], *GOOD["wrong_answers"]])
    assert "correct_index" not in question and "answer" not in question

    right = question["options"].index(GOOD["correct_answer"])
    url = f"/api/quizzes/{quiz['id']}/attempts"
    wrong = alice.post(url, json={"answers": {question["id"]: (right + 1) % 4}}).json()
    assert wrong["score"] == 0 and wrong["questions"][0]["correct_index"] == right
    assert wrong["questions"][0]["source_page_number"] == 2 and wrong["questions"][0]["answer"]
    assert alice.post(url, json={"answers": {question["id"]: right}}).json()["score"] == 1
    assert alice.post(url, json={"answers": {question["id"]: 9}}).status_code == 422
    progress = alice.get("/api/study/progress").json()
    assert progress["quizzes_completed"] == 2 and progress["average_score"] == 50
    assert alice.get("/api/quizzes").json()["items"][0]["best_score"] == 100


def test_bad_and_unsupported_questions_are_dropped(alice: Client, document: str, monkeypatch):
    bad = [
        GOOD | {"wrong_answers": ["Only one"]},
        GOOD | {"wrong_answers": ["labelled training data.", "b", "c"]},
        GOOD | {"source": 99},
        GOOD | {"question": "Who won the football cup?", "correct_answer": "The red team"},
        GOOD | {"question": " "},
    ]
    assert make_quiz(alice, document, monkeypatch, [*bad, GOOD, GOOD])["question_count"] == 1
    failed = make_quiz(alice, document, monkeypatch, bad)
    assert failed["status"] == "failed" and "well-supported" in failed["error_message"]


def test_items_with_invented_details_are_dropped(alice: Client, document: str, monkeypatch):
    invented = GOOD | {"explanation": "It uses labels, which were first drawn in Norway."}
    quiz = make_quiz(alice, document, monkeypatch, [invented], invented="Norway")
    assert quiz["status"] == "failed"


def test_the_same_fact_is_not_asked_twice(alice: Client, document: str, monkeypatch):
    again = GOOD | {"question": "What data does Supervised Learning use, then?"}
    assert make_quiz(alice, document, monkeypatch, [GOOD, again])["question_count"] == 1


def test_short_pages_are_used_too():
    def passage(text: str) -> Passage:
        return Passage(uuid.uuid4(), uuid.uuid4(), "Report", 0, 1, 1, "Page 1", None, text)

    long, short, caption = (
        passage("Long. " * 60),
        passage("A short page with one useful fact. " * 3),
        passage("Figure 1"),
    )
    assert study._source_passages([long, short, caption]) == [long, short]
    assert study._source_passages([caption]) == [caption]


def test_malformed_batch_is_replaced(alice: Client, document: str, monkeypatch):
    calls = []

    def reply(system, messages, schema, max_tokens, usage):
        calls.append(1)
        if len(calls) == 1:
            raise InvalidOutputError
        return schema.model_validate({"questions": [GOOD | {"source": 2}]})

    study_model(monkeypatch, reply)
    created = alice.post("/api/quizzes", json={"document_id": document, "count": 1}).json()
    assert alice.get(f"/api/quizzes/{created['id']}").json()["question_count"] == 1 and len(calls) == 2


def test_open_questions_include_model_answers(alice: Client, document: str, monkeypatch):
    item = {
        "question": "Explain supervised learning.",
        "answer": "It uses labelled training data to map inputs to outputs.",
    }
    quiz = make_quiz(alice, document, monkeypatch, [item], kind="open")
    assert quiz["questions"][0]["answer"] == item["answer"] and quiz["questions"][0]["options"] is None
    assert alice.post(f"/api/quizzes/{quiz['id']}/attempts", json={"answers": {}}).status_code == 422


def test_section_limits_the_source(alice: Client, document: str, monkeypatch):
    quiz = make_quiz(alice, document, monkeypatch, [GOOD], section="Supervised Learning")
    assert quiz["title"] == "Quiz: Supervised Learning" and quiz["status"] == "completed"


def test_flashcards_schedule_reviews(alice: Client, document: str, monkeypatch):
    def reply(system, messages, schema, max_tokens, usage):
        return schema.model_validate(
            {"cards": [{"front": "Clustering", "back": "Groups similar observations together", "source": 3}]}
        )

    study_model(monkeypatch, reply)
    deck_id = alice.post("/api/flashcards", json={"document_id": document, "count": 1}).json()["id"]
    deck = alice.get(f"/api/flashcards/{deck_id}").json()
    assert deck["card_count"] == deck["due_count"] == 1
    url = f"/api/flashcards/cards/{deck['cards'][0]['id']}/review"
    boxes = [alice.post(url, json={"knew_it": True}).json()["box"] for _ in range(6)]
    assert boxes == [1, 2, 3, 4, 5, 5]
    deck = alice.get(f"/api/flashcards/{deck_id}").json()
    assert deck["due_count"] == 0 and deck["mastered_count"] == 1
    assert alice.post(url, json={"knew_it": False}).json()["box"] == 0
    assert alice.get("/api/study/progress").json()["cards_due"] == 1


def test_study_pack_creates_every_part(alice: Client, document: str):
    created = alice.post("/api/study/packs", json={"document_id": document, "difficulty": "beginner"}).json()
    pack = alice.get(f"/api/study/packs/{created['id']}").json()
    assert {s["kind"] for s in pack["summaries"]} == {"short", "revision"}
    assert {q["kind"] for q in pack["quizzes"]} == {"mcq", "open"} and len(pack["decks"]) == 1
    assert len(alice.get("/api/study/packs").json()) == 1
    alice.delete(f"/api/study/packs/{pack['id']}")
    assert alice.get("/api/quizzes").json()["total"] == alice.get("/api/summaries").json()["total"] == 0


def test_dashboard_and_analytics_match_what_happened(alice: Client, document: str):
    alice.upload("bad.pdf", b"%PDF-1.7 broken")
    alice.ask("What is supervised learning?", [document])
    alice.ask("zebra volcano saxophone")
    summarise(alice, document)
    dashboard = alice.get("/api/analytics/dashboard").json()
    assert (dashboard["documents_total"], dashboard["documents_ready"], dashboard["documents_failed"]) == (
        2,
        1,
        1,
    )
    assert dashboard["conversations_total"] == dashboard["questions_total"] == 2
    assert dashboard["summaries_total"] == 1 and dashboard["storage_bytes"] > 0
    assert {a["action"] for a in dashboard["recent_activity"]} == {"uploaded", "asked", "generated"}
    data = alice.get("/api/analytics", params={"days": 7}).json()
    assert len(data["uploads"]) == 7 and sum(d["count"] for d in data["uploads"]) == 2
    assert sum(d["count"] for d in data["questions"]) == 2
    assert data["outcomes"] == {"answered": 1, "not_found": 1, "unverified": 0}
    assert data["top_documents"][0]["id"] == document and 0 <= data["supported_citation_rate"] <= 1


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("This is right because passage 2 states it.", "This is right because the document states it."),
        ("Passages 1 and 3 explain this [1].", "The source passages explain this."),
        ("Order is kept within a key (passage 4).", "Order is kept within a key."),
        ("The safe passage of ships matters.", "The safe passage of ships matters."),
    ],
)
def test_explanations_do_not_mention_internal_passage_numbers(written: str, shown: str):
    assert study._without_ids(written) == shown
