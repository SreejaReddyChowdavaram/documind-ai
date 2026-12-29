"""Exercises the real provider adapters against a local HTTP server that speaks each vendor's format.

This checks request building, streaming, usage and error handling. It does not contact any vendor.
"""

import json
import logging
import sys
import threading
import uuid
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import boto3
import pytest
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import ProviderError
from app.core.logging import JsonFormatter, Redact
from app.providers.anthropic_llm import AnthropicLLM
from app.providers.base import Usage
from app.providers.ollama import OllamaEmbeddings, OllamaLLM
from app.providers.openai_compatible import OpenAIEmbeddings, OpenAILLM
from app.providers.registry import get_embedder
from app.reindex import reindex
from app.services.ai import AIGateway

Reply = tuple[int, str, str] | tuple[int, str, str, dict[str, str]]


class Shape(BaseModel):
    name: str


class Server:
    def __init__(self) -> None:
        self.requests: list[tuple[str, dict]] = []
        self.replies: list[Reply] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.requests.append((self.path, body))
                reply = owner.replies.pop(0) if len(owner.replies) > 1 else owner.replies[0]
                status, kind, content = reply[:3]
                self.send_response(status)
                for name, value in (reply[3] if len(reply) > 3 else {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(content.encode())))
                self.end_headers()
                self.wfile.write(content.encode())

            def log_message(self, *args: object) -> None: ...

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def reply(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.requests.clear()


@pytest.fixture
def server(settings: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    instance = Server()
    settings(
        ollama_base_url=instance.url, openai_base_url=instance.url, openai_api_key="test-key",
        anthropic_api_key="test-key", ai_timeout_seconds=5,
    )  # fmt: skip
    monkeypatch.setenv("ANTHROPIC_BASE_URL", instance.url)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    yield instance
    instance.http.shutdown()


def jsonl(*events: dict) -> Reply:
    return 200, "application/x-ndjson", "\n".join(json.dumps(e) for e in events)


def sse(*events: dict, named: bool = False, done: bool = False) -> Reply:
    lines = [(f"event: {e['type']}\n" if named else "") + f"data: {json.dumps(e)}\n\n" for e in events]
    return 200, "text/event-stream", "".join(lines) + ("data: [DONE]\n\n" if done else "")


def body(data: dict, status: int = 200, **headers: str) -> Reply:
    return status, "application/json", json.dumps(data), {k.replace("_", "-"): v for k, v in headers.items()}


HELLO = [{"role": "user", "content": "Hi"}]


def test_ollama(server: Server):
    usage = Usage()
    server.reply(
        jsonl(
            {"message": {"content": "Hel"}},
            {"message": {"content": "lo"}, "done": True, "prompt_eval_count": 7, "eval_count": 2},
        )
    )
    assert "".join(OllamaLLM("m").stream("sys", HELLO, 50, usage)) == "Hello"
    assert (usage.input_tokens, usage.output_tokens) == (7, 2)
    sent = server.requests[0][1]
    assert (
        sent["options"]["num_ctx"] == 8192
        and sent["think"] is False
        and sent["messages"][0]["role"] == "system"
    )

    server.reply(body({"message": {"content": '{"name": "circle"}'}}))
    assert OllamaLLM("m").generate_json("s", HELLO, Shape, 50, usage).name == "circle"
    assert server.requests[0][1]["format"]["properties"]["name"]
    server.reply(body({"message": {"content": '{"nam'}}))
    with pytest.raises(ProviderError, match="incomplete"):
        OllamaLLM("m").generate_json("s", HELLO, Shape, 50, usage)

    server.reply(body({"embeddings": [[0.1, 0.2]], "prompt_eval_count": 3}))
    assert OllamaEmbeddings("e").embed(["x"], usage) == [[0.1, 0.2]]


def test_ollama_retries_server_errors_and_explains_a_missing_model(server: Server):
    ok = jsonl({"message": {"content": "ok"}, "done": True})
    server.reply(body({}, 500), ok)
    assert "".join(OllamaLLM("m").stream("s", HELLO, 5, Usage())) == "ok"
    server.reply(body({"error": "not found"}, 404))
    with pytest.raises(ProviderError, match="ollama pull m") as caught:
        list(OllamaLLM("m").stream("s", HELLO, 5, Usage()))
    assert caught.value.retryable is False and len(server.requests) == 1


def test_ollama_unreachable(settings: Callable[..., None], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    settings(ollama_base_url="http://127.0.0.1:9")
    with pytest.raises(ProviderError, match="Ollama is running"):
        OllamaEmbeddings("e").embed(["x"], Usage())


def test_openai(server: Server):
    base = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m"}
    chunk = lambda text: base | {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]}  # noqa: E731
    stop = base | {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    final = base | {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}}
    server.reply(sse(chunk("Hel"), chunk("lo"), stop, final, done=True))
    usage = Usage()
    assert "".join(OpenAILLM("m").stream("s", HELLO, 50, usage)) == "Hello"
    assert (usage.input_tokens, usage.output_tokens) == (9, 4)

    server.reply(sse(chunk("Hel")))
    with pytest.raises(ProviderError, match="before finishing"):
        list(OpenAILLM("m").stream("s", HELLO, 50, usage))

    message = {"role": "assistant", "content": '{"name": "square"}'}
    server.reply(
        body(
            base
            | {
                "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            }
        )
    )
    assert OpenAILLM("m").generate_json("s", HELLO, Shape, 50, usage).name == "square"

    data = [{"object": "embedding", "index": 0, "embedding": [0.5, 0.5]}]
    server.reply(
        body({"object": "list", "model": "e", "data": data, "usage": {"prompt_tokens": 2, "total_tokens": 2}})
    )
    assert OpenAIEmbeddings("e").embed(["x"], usage) == [[0.5, 0.5]]
    assert server.requests[0][1]["dimensions"] == 1024


def anthropic_message(text: str, stop: str = "end_turn") -> dict:
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m", "stop_reason": stop, "stop_sequence": None,
        "content": [{"type": "text", "text": text}] if text else [], "usage": {"input_tokens": 11, "output_tokens": 6},
    }  # fmt: skip


def anthropic_stream(text: str, stop: str = "end_turn") -> Reply:
    return sse(
        {"type": "message_start", "message": anthropic_message("", None) | {"content": []}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 6},
        },
        {"type": "message_stop"},
        named=True,
    )


def test_anthropic(server: Server):
    usage = Usage()
    server.reply(anthropic_stream("Hello"))
    assert "".join(AnthropicLLM("m").stream("sys", HELLO, 50, usage)) == "Hello"
    assert (usage.input_tokens, usage.output_tokens) == (11, 6)
    path, sent = server.requests[0]
    assert path.startswith("/v1/messages") and sent["system"] == "sys" and sent["max_tokens"] == 16_000

    server.reply(body(anthropic_message('{"name": "triangle"}')))
    assert AnthropicLLM("m").generate_json("s", HELLO, Shape, 50, usage).name == "triangle"
    assert server.requests[0][1]["output_config"]["format"]["type"] == "json_schema"

    server.reply(anthropic_stream("", "refusal"))
    with pytest.raises(ProviderError, match="declined"):
        list(AnthropicLLM("m").stream("s", HELLO, 50, usage))


@pytest.mark.parametrize("provider", [AnthropicLLM, OpenAILLM])
@pytest.mark.parametrize(
    ("status", "words", "retryable"),
    [
        (401, "credentials", False),
        (404, "does not exist", False),
        (429, "busy", True),
        (500, "having problems", True),
        (529, "having problems", True),
    ],
)
def test_vendor_errors_become_clear_messages(
    server: Server, provider, status: int, words: str, retryable: bool
):
    kind = {401: "authentication_error", 404: "not_found_error", 429: "rate_limit_error"}.get(
        status, "api_error"
    )
    server.reply(body({"type": "error", "error": {"type": kind, "message": "secret detail"}}, status))
    with pytest.raises(ProviderError, match=words) as caught:
        list(provider("m").stream("s", HELLO, 5, Usage()))
    assert caught.value.retryable is retryable and "secret detail" not in caught.value.message
    # The first try and two more, or only the first when repeating cannot help.
    assert len(server.requests) == (3 if retryable else 1)


@pytest.mark.parametrize("provider", [AnthropicLLM, OpenAILLM])
@pytest.mark.parametrize(
    ("status", "message", "words"),
    [
        (400, "Your credit balance is too low to access the API", "out of credit"),
        (429, "You exceeded your current quota (insufficient_quota)", "out of credit"),
        (400, "prompt is too long: 210000 tokens > 200000 maximum", "too long"),
    ],
)
def test_errors_that_waiting_cannot_fix(server: Server, provider, status: int, message: str, words: str):
    server.reply(body({"type": "error", "error": {"type": "error", "message": message}}, status))
    with pytest.raises(ProviderError, match=words) as caught:
        provider("m").generate_json("s", HELLO, Shape, 5, Usage())
    assert not caught.value.retryable and len(server.requests) == 1


@pytest.mark.parametrize("provider", [AnthropicLLM, OpenAILLM])
def test_a_rate_limit_is_waited_for_only_when_short(server: Server, provider, monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)
    limited = {"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}}
    server.reply(body(limited, 429, retry_after="2"))
    with pytest.raises(ProviderError, match="busy"):
        list(provider("m").stream("s", HELLO, 5, Usage()))
    assert len(waits) == 2 and all(2 <= w <= 2.5 for w in waits)

    waits.clear()
    server.reply(body(limited, 429, retry_after="3600"))
    with pytest.raises(ProviderError, match="busy") as caught:
        list(provider("m").stream("s", HELLO, 5, Usage()))
    # Background jobs use this to come back later.
    assert waits == [] and caught.value.retry_after == 3600


@pytest.mark.parametrize("provider", [AnthropicLLM, OpenAILLM, OllamaLLM])
def test_an_outage_and_a_slow_provider_are_told_apart(server: Server, provider, settings, monkeypatch):
    settings(ai_timeout_seconds=0.3)
    release = threading.Event()
    monkeypatch.setattr(server.http.RequestHandlerClass, "do_POST", lambda self: release.wait(5))
    with pytest.raises(ProviderError, match="too long to respond") as caught:
        provider("m").generate_json("s", HELLO, Shape, 5, Usage())
    release.set()
    assert caught.value.timed_out

    settings(ollama_base_url="http://127.0.0.1:9", openai_base_url="http://127.0.0.1:9", ai_timeout_seconds=5)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(ProviderError, match=r"Cannot reach|took too long") as caught:
        provider("m").generate_json("s", HELLO, Shape, 5, Usage())
    assert caught.value.retryable and not caught.value.timed_out


def test_vectors_of_the_wrong_size_are_refused(alice, monkeypatch):
    monkeypatch.setattr(get_embedder(), "embed", lambda texts, usage: [[0.1, 0.2] for _ in texts])
    with pytest.raises(ProviderError, match="must return 1024"):
        AIGateway(uuid.UUID(alice.user["id"])).embed(["x"], "search")


def test_changing_the_embedding_model_needs_a_reindex(alice, ml_pdf: bytes, monkeypatch):
    alice.ready("ml.pdf", ml_pdf)
    find = lambda: alice.get("/api/documents/search", params={"q": "labelled training data"})  # noqa: E731
    assert find().json()
    monkeypatch.setattr(get_embedder(), "model", "another-model", raising=False)
    assert find().json()["error"]["code"] == "reindex_needed"
    assert reindex() > 0 and reindex() == 0
    assert "labelled" in find().json()[0]["text"]


def test_secrets_are_removed_from_logs():
    formatter = Redact(JsonFormatter(), ["my-configured-secret"])
    leaks = [
        "my-configured-secret", "sk-ant-api03-abcdefgh", "AKIAABCDEFGHIJKLMNOP", "dm_" + "x" * 30,
        "Authorization: Bearer abcdefghijkl", "/reset-password#token=abcdefghijkl", "postgresql://user:pa55word@db/x",
    ]  # fmt: skip
    try:
        raise ValueError(" ".join(leaks))
    except ValueError:
        record = logging.LogRecord(
            "x", logging.ERROR, "f", 1, "failed: " + " ".join(leaks), (), sys.exc_info()
        )
    line = formatter.format(record)
    for word in ("my-configured", "sk-ant", "AKIA", "dm_x", "abcdefghijkl", "pa55word"):
        assert word not in line
    assert json.loads(line)["message"].startswith("failed: [redacted]") and "@db/x" in line


@pytest.mark.parametrize("provider", [AnthropicLLM, OpenAILLM])
def test_missing_key_is_explained(settings: Callable[..., None], provider):
    settings(anthropic_api_key=None, openai_api_key=None)
    with pytest.raises(ProviderError, match="API_KEY is missing"):
        provider("m")


def test_production_refuses_unsafe_settings(monkeypatch: pytest.MonkeyPatch):
    # conftest disables extraction isolation for test speed; clear it so production defaults are verified.
    monkeypatch.delenv("ISOLATE_EXTRACTION", raising=False)
    good = {"environment": "production", "jwt_secret": "s" * 40, "database_url": "postgresql://x", "llm_provider": "ollama",
            "embedding_provider": "ollama", "cors_origins": "https://app.example.com", "isolate_extraction": True}  # fmt: skip
    Settings(_env_file=None, **good)
    for bad in ({"llm_provider": "mock"}, {"cors_origins": "*"}, {"jwt_secret": "short"}, {"storage_backend": "s3"},
                {"jwt_secret": "replace-with-a-long-random-string-000000"}, {"isolate_extraction": False}):  # fmt: skip
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(good | bad))


def test_s3_storage_round_trip(
    settings: Callable[..., None], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from moto import mock_aws

    from app.core.errors import NotFoundError
    from app.services.storage import S3Storage

    settings(
        s3_bucket="documents",
        s3_region="us-east-1",
        s3_access_key_id="x",
        s3_secret_access_key="y",
        s3_endpoint_url=None,
    )
    source = tmp_path / "a.txt"
    source.write_bytes(b"stored")
    with mock_aws():
        boto3.client(
            "s3", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y"
        ).create_bucket(Bucket="documents")
        storage = S3Storage()
        storage.save("u/1.txt", source)
        with storage.open("u/1.txt") as stream:
            assert stream.read() == b"stored"
        storage.delete("u/1.txt")
        with pytest.raises(NotFoundError, match="no longer in storage"):
            storage.open("u/1.txt")


def test_health_and_api_docs(anonymous):
    assert anonymous.get("/api/health").json() == {"status": "ok", "database": True, "queue": True}
    response = anonymous.get("/api/openapi.json")
    assert response.status_code == 200 and response.headers["x-frame-options"] == "DENY"
    assert anonymous.get("/api/nothing-here").json()["error"]["code"] == "http_error"
