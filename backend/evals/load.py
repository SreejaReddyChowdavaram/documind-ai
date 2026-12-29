"""Measures how long chat takes while quizzes are being written, on a running application.

    python -m evals.load --url http://localhost:8080 --quizzes 3

Uses a temporary account, which it deletes at the end.
"""

import argparse
import json
import statistics
import time
import uuid
from pathlib import Path

import httpx

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "Distributed Queues.pdf"
QUESTIONS = [
    "What is a distributed queue used for?",
    "How are failed messages handled?",
    "What does this document say about ordering?",
]


def ask(client: httpx.Client, conversation: str, question: str) -> tuple[float, float, str]:
    """Seconds until the first word and until the finished answer."""
    started = time.perf_counter()
    first, last = 0.0, {}
    with client.stream("POST", f"/api/chat/{conversation}", json={"question": question}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line[6:])
                if last["type"] == "token" and not first:
                    first = time.perf_counter() - started
    total = time.perf_counter() - started
    return first or total, total, last["type"]


def measure(client: httpx.Client, label: str) -> None:
    results = []
    for question in QUESTIONS:
        conversation = client.post("/api/conversations", json={}).json()["id"]
        results.append(ask(client, conversation, question))
    failed = sum(kind != "done" for _, _, kind in results)
    print(
        f"{label}: first word median {statistics.median(r[0] for r in results):.1f} s, "
        f"max {max(r[0] for r in results):.1f} s; whole answer median "
        f"{statistics.median(r[1] for r in results):.1f} s; {failed} of {len(results)} failed",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--quizzes", type=int, default=3)
    options = parser.parse_args()
    password = uuid.uuid4().hex
    with httpx.Client(base_url=options.url, timeout=400) as client:
        account = {
            "name": "Load test",
            "email": f"load-{uuid.uuid4().hex[:10]}@example.com",
            "password": password,
        }
        response = client.post("/api/auth/register", json=account)
        response.raise_for_status()
        client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        try:
            with SAMPLE.open("rb") as handle:
                document = client.post("/api/documents/upload", files={"file": (SAMPLE.name, handle)}).json()[
                    "id"
                ]
            started = time.perf_counter()
            while (status := client.get(f"/api/documents/{document}").json()["status"]) != "completed":
                assert status != "failed" and time.perf_counter() - started < 300, status
                time.sleep(1)
            print(f"document ready after {time.perf_counter() - started:.1f} s", flush=True)
            measure(client, "warm-up")
            measure(client, "idle")
            started = time.perf_counter()
            for _ in range(options.quizzes):
                client.post("/api/quizzes", json={"document_id": document, "count": 5}).raise_for_status()
            time.sleep(3)
            measure(client, f"with {options.quizzes} quizzes")
            while any(
                q["status"] in ("queued", "processing") for q in client.get("/api/quizzes").json()["items"]
            ):
                assert time.perf_counter() - started < 600
                time.sleep(1)
            states = [q["status"] for q in client.get("/api/quizzes").json()["items"]]
            print(f"quizzes finished after {time.perf_counter() - started:.1f} s: {states}", flush=True)
        finally:
            client.post("/api/users/me/delete", json={"password": password}).raise_for_status()


if __name__ == "__main__":
    main()
