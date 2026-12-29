"""The MCP server, called the way a client calls it, against the real API."""

import asyncio
from typing import Any

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import mcp_server
from tests.conftest import Client


@pytest.fixture
def token(alice: Client, monkeypatch: pytest.MonkeyPatch) -> str:
    value = alice.post("/api/users/me/tokens", json={"name": "Claude Desktop"}).json()["token"]
    monkeypatch.setenv("DOCUMIND_URL", "http://testserver")
    monkeypatch.setenv("DOCUMIND_TOKEN", value)

    def request(method: str, url: str, timeout: float, **options: Any) -> httpx.Response:
        return alice.request(method, url.removeprefix("http://testserver"), **options)

    monkeypatch.setattr(httpx, "request", request)
    return value


def call(name: str, arguments: dict | None = None) -> str:
    return str(asyncio.run(mcp_server.mcp.call_tool(name, arguments or {})))


def test_tools_list_search_and_answer(alice: Client, ml_pdf: bytes, token: str):
    document = alice.ready("ml.pdf", ml_pdf)
    assert document["id"] in call("list_documents")
    assert "supervised" in call("search_documents", {"query": "supervised learning"}).lower()
    assert "outcome" in call("ask", {"question": "What is supervised learning?"})


def test_a_wrong_token_is_reported(alice: Client, token: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOCUMIND_TOKEN", "dm_wrong")
    with pytest.raises(ToolError):
        call("list_documents")
