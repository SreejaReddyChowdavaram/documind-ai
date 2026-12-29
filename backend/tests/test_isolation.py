"""User B must not reach anything of user A's, by any route, even knowing every id."""

import pytest

from tests.conftest import PASSWORD, Client


@pytest.fixture
def ids(alice: Client, ml_pdf: bytes) -> dict[str, str]:
    document = alice.ready("ml.pdf", ml_pdf)["id"]
    second = alice.ready("two.txt", b"Supervised learning again, described in a second document. " * 5)["id"]
    quiz = alice.post("/api/quizzes", json={"document_id": document, "count": 2}).json()["id"]
    deck = alice.post("/api/flashcards", json={"document_id": document, "count": 2}).json()["id"]
    return {
        "document": document,
        "second": second,
        "collection": alice.post("/api/collections", json={"name": "Private"}).json()["id"],
        "conversation": alice.post("/api/conversations", json={"document_ids": [document]}).json()["id"],
        "summary": alice.post("/api/summaries", json={"document_ids": [document]}).json()["id"],
        "quiz": quiz,
        "deck": deck,
        "card": alice.get(f"/api/flashcards/{deck}").json()["cards"][0]["id"],
        "pack": alice.post("/api/study/packs", json={"document_id": document}).json()["id"],
        "token": alice.post("/api/users/me/tokens", json={"name": "t"}).json()["id"],
        "session": alice.get("/api/users/me/sessions").json()[0]["id"],
    }


def test_every_route_treats_foreign_ids_as_missing(alice: Client, bob: Client, ids: dict[str, str]):
    d, c = ids["document"], ids["collection"]
    requests = [
        ("GET", f"/documents/{d}", None),
        ("PATCH", f"/documents/{d}", {"title": "stolen"}),
        ("DELETE", f"/documents/{d}", None),
        ("POST", f"/documents/{d}/cancel", None),
        ("GET", f"/documents/{d}/file", None),
        ("GET", f"/documents/{d}/file-link", None),
        ("GET", f"/documents/{d}/pages", None),
        ("GET", f"/documents/{d}/sections", None),
        ("POST", f"/documents/{d}/reprocess", None),
        ("GET", f"/documents/search?q=learning&document_id={d}", None),
        ("GET", f"/collections/{c}", None),
        ("PUT", f"/collections/{c}", {"name": "x"}),
        ("DELETE", f"/collections/{c}", None),
        ("POST", f"/collections/{c}/documents", {"document_ids": [d]}),
        ("DELETE", f"/collections/{c}/documents/{d}", None),
        ("GET", f"/conversations/{ids['conversation']}", None),
        ("PATCH", f"/conversations/{ids['conversation']}", {"title": "x"}),
        ("DELETE", f"/conversations/{ids['conversation']}", None),
        ("POST", f"/chat/{ids['conversation']}", {"question": "What is this?"}),
        ("POST", "/conversations", {"document_ids": [d]}),
        ("POST", "/chat/ask", {"question": "learning", "document_ids": [d]}),
        ("POST", "/summaries", {"document_ids": [d]}),
        ("POST", "/summaries", {"document_ids": [d, ids["second"]], "kind": "compare"}),
        ("GET", f"/summaries/{ids['summary']}", None),
        ("POST", f"/summaries/{ids['summary']}/cancel", None),
        ("POST", f"/summaries/{ids['summary']}/retry", None),
        ("DELETE", f"/summaries/{ids['summary']}", None),
        ("POST", "/quizzes", {"document_id": d}),
        ("GET", f"/quizzes/{ids['quiz']}", None),
        ("POST", f"/quizzes/{ids['quiz']}/attempts", {"answers": {}}),
        ("POST", f"/quizzes/{ids['quiz']}/cancel", None),
        ("POST", f"/quizzes/{ids['quiz']}/retry", None),
        ("DELETE", f"/quizzes/{ids['quiz']}", None),
        ("POST", "/flashcards", {"document_id": d}),
        ("GET", f"/flashcards/{ids['deck']}", None),
        ("POST", f"/flashcards/cards/{ids['card']}/review", {"knew_it": True}),
        ("POST", f"/flashcards/{ids['deck']}/cancel", None),
        ("POST", f"/flashcards/{ids['deck']}/retry", None),
        ("DELETE", f"/flashcards/{ids['deck']}", None),
        ("POST", "/study/packs", {"document_id": d}),
        ("GET", f"/study/packs/{ids['pack']}", None),
        ("DELETE", f"/study/packs/{ids['pack']}", None),
        ("DELETE", f"/users/me/sessions/{ids['session']}", None),
        ("DELETE", f"/users/me/tokens/{ids['token']}", None),
    ]
    results = {(m, p): bob.request(m, "/api" + p, json=body).status_code for m, p, body in requests}
    assert {k: v for k, v in results.items() if v != 404} == {}
    # Alice's data is untouched.
    assert alice.get(f"/api/documents/{d}").json()["title"] == "ml"
    assert alice.get(f"/api/conversations/{ids['conversation']}").json()["messages"] == []


def test_routes_covered_above_are_all_routes_with_an_id(ids: dict[str, str]):
    """Fails when a new route with an id is added, as a reminder to add it to the test above."""
    from app.main import app

    paths = {p for p in app.openapi()["paths"] if "{" in p}
    assert len(paths) == 26, sorted(paths)


def test_lists_search_and_statistics_show_only_own_data(alice: Client, bob: Client, ids: dict[str, str]):
    for path in ("documents", "conversations", "summaries", "quizzes", "flashcards", "analytics/activity"):
        assert bob.get(f"/api/{path}").json()["total"] == 0, path
        assert alice.get(f"/api/{path}").json()["total"] > 0, path
    assert bob.get("/api/collections").json() == bob.get("/api/study/packs").json() == []
    assert bob.get("/api/documents/search", params={"q": "supervised learning"}).json() == []
    assert bob.ask("What is supervised learning?")["outcome"] == "not_found"
    dashboard = bob.get("/api/analytics/dashboard").json()
    assert dashboard["documents_total"] == dashboard["storage_bytes"] == 0
    assert bob.get("/api/usage").json()["storage_bytes"] == 0


def test_foreign_document_cannot_be_added_to_own_collection(bob: Client, ids: dict[str, str]):
    mine = bob.post("/api/collections", json={"name": "Mine"}).json()["id"]
    response = bob.post(f"/api/collections/{mine}/documents", json={"document_ids": [ids["document"]]})
    assert response.status_code == 404


def test_deleting_an_account_removes_everything_and_only_that_account(
    alice: Client, bob: Client, ids, ml_pdf
):
    from pathlib import Path

    from app.core.config import get_settings

    bob.ready("bob.pdf", ml_pdf)
    root = Path(get_settings().storage_dir)
    assert alice.post("/api/users/me/delete", json={"password": "wrong"}).status_code == 422
    assert alice.post("/api/users/me/delete", json={"password": PASSWORD}).status_code == 204
    assert not [p for p in (root / alice.user["id"]).rglob("*") if p.is_file()]
    assert alice.get("/api/users/me").status_code == 401
    assert bob.get("/api/documents").json()["total"] == 1
    assert [p for p in (root / bob.user["id"]).rglob("*") if p.is_file()]
