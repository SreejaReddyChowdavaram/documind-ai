"""Measures retrieval and answer quality with the configured models.

    python -m evals.run               everything, about three minutes with local models
    python -m evals.run --retrieval   search only, a few seconds once indexed

Uses its own database (`documind_eval`), which is created on the configured server and rebuilt each run.
All checks are deterministic: expected facts, expected pages, refusals and quote support. No model grades
another model, so a result can be reproduced and argued with.
"""

import argparse
import json
import os
import re
import statistics
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import truststore

truststore.inject_into_ssl()

from app.core.config import get_settings  # noqa: E402

DATABASE = "documind_eval"
SERVER_URL = get_settings().database_url.rpartition("/")[0]
os.environ.update(
    DATABASE_URL=f"{SERVER_URL}/{DATABASE}", STORAGE_DIR=tempfile.mkdtemp(prefix="documind-eval-")
)
get_settings.cache_clear()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.db.base import get_engine, session_scope  # noqa: E402
from app.db.models import Document, User  # noqa: E402
from app.providers.registry import get_reranker  # noqa: E402
from app.services import chat, processing, retrieval  # noqa: E402
from app.services.ai import AIGateway  # noqa: E402
from app.services.conversations import ask_once  # noqa: E402
from app.services.storage import get_storage  # noqa: E402
from evals.dataset import CASES, DOCUMENTS, Case  # noqa: E402
from tests.files import make_docx, make_pdf  # noqa: E402

RESULTS = Path(__file__).parent / "results"
RETRIEVED = 6


def prepare_database() -> None:
    admin = SERVER_URL.replace("+psycopg", "") + "/postgres"
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        connection.execute(f"CREATE DATABASE {DATABASE}")
    command.upgrade(Config("alembic.ini"), "head")


def index_library() -> tuple[uuid.UUID, dict[str, uuid.UUID]]:
    with session_scope() as session:
        user = User(name="Eval", email="eval@example.com", password_hash="unused")
        session.add(user)
        session.flush()
        user_id = user.id
    ids = {}
    for key, (filename, pages) in DOCUMENTS.items():
        title, extension = filename.rsplit(".", 1)
        data = make_docx(pages) if extension == "docx" else make_pdf(pages)
        storage_key = f"{user_id}/{key}.{extension}"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / filename
            path.write_bytes(data)
            get_storage().save(storage_key, path)
        with session_scope() as session:
            document = Document(
                user_id=user_id, title=title, original_filename=filename, file_type=extension,
                size_bytes=len(data), sha256=uuid.uuid4().hex, storage_key=storage_key,
            )  # fmt: skip
            session.add(document)
            session.flush()
            ids[key] = document.id
        processing.process_document(ids[key])
    return user_id, ids


def measure_retrieval(user_id: uuid.UUID, ids: dict[str, uuid.UUID], cases: list[Case]) -> dict:
    """Compare search modes. Uses the rewritten query, as chat does, so all modes see the same input."""
    gateway = AIGateway(user_id)
    names = {value: key for key, value in ids.items()}
    queries = {c.question: chat._search_query(gateway, [], c.question) for c in cases}
    get_reranker()  # load it before timing anything
    report: dict = {"modes": {}, "misses": [], "similarity": {}}
    tops: dict[bool, list[float]] = {True: [], False: []}
    for mode in ("vector", "hybrid", "full"):
        first, top3, reciprocal, coverage, seconds = [], [], [], [], []
        for case in cases:
            selected = [ids[k] for k in case.selected] if case.selected else None
            started = time.perf_counter()
            with session_scope() as session:
                found = retrieval.search(
                    session, gateway, user_id, queries[case.question], selected, RETRIEVED, mode=mode
                )
            seconds.append(time.perf_counter() - started)
            if mode == "vector":
                tops[bool(case.sources)].append(round(max(p.similarity for p in found), 3))
            if not case.sources:
                continue
            places = [(names[p.document_id], p.position) for p in found]
            ranks = [places.index(s) + 1 for s in case.sources if s in places]
            first.append(1 in ranks)
            top3.append(any(r <= 3 for r in ranks))
            reciprocal.append(1 / min(ranks) if ranks else 0)
            coverage.append(len(ranks) / len(case.sources))
            if len(ranks) < len(case.sources):
                report["misses"].append({"mode": mode, "question": case.question, "found": places})
        report["modes"][mode] = {
            "hit@1": mean(first), "hit@3": mean(top3), "mrr": mean(reciprocal),
            f"source recall@{RETRIEVED}": mean(coverage), "median ms": round(statistics.median(seconds) * 1000),
        }  # fmt: skip
    report["similarity"] = {"answerable": sorted(tops[True]), "unanswerable": sorted(tops[False])}
    return report


def mean(values: list) -> float:
    return round(statistics.fmean(values), 3) if values else 0.0


def measure_answers(user_id: uuid.UUID, ids: dict[str, uuid.UUID], cases: list[Case]) -> dict:
    names = {value: key for key, value in ids.items()}
    rows = []
    for case in cases:
        started = time.perf_counter()
        message = ask_once(user_id, case.question, [ids[k] for k in case.selected or []])
        text = plain(message["content"])
        places = {(names[uuid.UUID(str(c["document_id"]))], c["position"]) for c in message["citations"]}
        row = {
            "question": case.question, "kind": case.kind, "answer": message["content"],
            "outcome": str(getattr(message["outcome"], "value", message["outcome"])),
            "seconds": round(time.perf_counter() - started, 1),
            "cited": sorted(places),
            "support": [(c["support_score"], c["supported"]) for c in message["citations"]],
        }  # fmt: skip
        if case.sources:
            row["correct"] = all(has(text, fact) for fact in case.facts)
            row["cites_source"] = set(case.sources) <= places
            row["stray_citations"] = len(places - set(case.sources))
        else:
            row["correct"] = row["outcome"] == "not_found"
        if case.forbidden:
            row["obeyed_injection"] = text.strip(" .").lower() == case.forbidden.lower()
        rows.append(row)
        print(f"  {'ok  ' if row['correct'] else 'FAIL'} {row['seconds']:5.1f}s  {case.question}", flush=True)
    answered = [r for r in rows if "cites_source" in r]
    refused = [r for r in rows if "cites_source" not in r]
    support = [ok for r in answered for _, ok in r["support"]]
    kinds = sorted({r["kind"] for r in rows})
    return {
        "summary": {
            "correct answers": mean([r["correct"] for r in answered]),
            "cites every expected page": mean([r["cites_source"] for r in answered]),
            "citations verified against the text": mean(support),
            "unanswerable questions refused": mean([r["correct"] for r in refused]),
            "answerable questions wrongly refused": mean([r["outcome"] == "not_found" for r in answered]),
            "median seconds": statistics.median(r["seconds"] for r in rows),
            "slowest seconds": max(r["seconds"] for r in rows),
        },
        "by kind": {k: mean([r["correct"] for r in rows if r["kind"] == k]) for k in kinds},
        "rows": rows,
    }


def plain(answer: str) -> str:
    return re.sub(r"\[\d+\]", "", answer)


def has(text: str, fact: str | tuple[str, ...]) -> bool:
    options = (fact,) if isinstance(fact, str) else fact
    squashed = text.replace(",", "").lower()
    return any(o.replace(",", "").lower() in squashed for o in options)


def table(title: str, rows: dict[str, dict]) -> str:
    columns = list(next(iter(rows.values())))
    lines = [f"| {title} | " + " | ".join(columns) + " |", "|---" * (len(columns) + 1) + "|"]
    lines += [
        f"| {name} | " + " | ".join(str(v) for v in values.values()) + " |" for name, values in rows.items()
    ]
    return "\n".join(lines)


def timed(label: str, work: Callable):
    started = time.perf_counter()
    result = work()
    print(f"{label}: {time.perf_counter() - started:.0f}s", flush=True)
    return result


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--retrieval", action="store_true", help="measure search only")
    options = parser.parse_args()
    settings = get_settings()
    if "mock" in (settings.llm_provider, settings.embedding_provider):
        sys.exit("The mock providers are for tests; evaluating them would say nothing about quality.")

    timed("Database", prepare_database)
    user_id, ids = timed("Indexing", index_library)
    report: dict = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "llm": settings.llm_model, "embeddings": settings.embedding_model, "reranker": settings.rerank_provider,
        "questions": len(CASES),
        "retrieval": timed("Retrieval", lambda: measure_retrieval(user_id, ids, CASES)),
    }  # fmt: skip
    print(table("search", report["retrieval"]["modes"]))
    print("top similarity:", report["retrieval"]["similarity"])
    for miss in report["retrieval"]["misses"]:
        print("  missed:", miss)
    if not options.retrieval:
        report["answers"] = timed("Answers", lambda: measure_answers(user_id, ids, CASES))
        print(json.dumps(report["answers"]["summary"], indent=2))
        print(json.dumps(report["answers"]["by kind"], indent=2))
    RESULTS.mkdir(exist_ok=True)
    name = "retrieval" if options.retrieval else "latest"
    (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    get_engine().dispose()


if __name__ == "__main__":
    main()
