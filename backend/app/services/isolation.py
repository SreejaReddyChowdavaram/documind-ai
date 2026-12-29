"""Opens uploaded files in a separate process that holds no secrets.

The libraries that read PDF, Office and image files are large and written partly in C. If a crafted file
ever took control of one, it would find a process without the database password, API keys or signing key,
with a memory limit, and unable to write files. It could still open network connections: DEPLOYMENT_GUIDE.md
says how to restrict those.
"""

import json
import logging
import os
import subprocess
import sys
import threading
from dataclasses import asdict
from pathlib import Path

from app.core.config import ISOLATED, get_settings
from app.services.extraction import ExtractionError, Progress, Unit, extract

logger = logging.getLogger(__name__)
BACKEND = Path(__file__).resolve().parents[2]
# Needed to start Python and find libraries. Everything else, secrets included, is left out.
PASSED_ON = (
    "PATH",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "LD_LIBRARY_PATH",
)
PR_SET_PDEATHSIG, PR_SET_DUMPABLE = 1, 4


def environment() -> dict[str, str]:
    settings = get_settings()
    return {name: os.environ[name] for name in PASSED_ON if name in os.environ} | {
        ISOLATED: "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OCR_PROVIDER": settings.ocr_provider,
        "MAX_PAGES_PER_DOCUMENT": str(settings.max_pages_per_document),
        "EXTRACTION_MEMORY_MB": str(settings.extraction_memory_mb),
        # Required settings that this process never uses.
        "JWT_SECRET": "not-a-secret-" + "0" * 32,
        "DATABASE_URL": "postgresql+psycopg://nobody@localhost/none",
    }


def extract_isolated(path: Path, file_type: str, progress: Progress) -> list[Unit]:
    if not get_settings().isolate_extraction:
        return extract(path, file_type, progress)
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "app.services.isolation", str(path), file_type],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        cwd=BACKEND,
        env=environment(),
        encoding="utf-8",
    )
    output = process.stdout
    if output is None:  # never, with PIPE
        raise RuntimeError("The child process has no output")
    timed_out = threading.Event()

    def stop() -> None:
        timed_out.set()
        process.kill()

    timer = threading.Timer(get_settings().document_timeout_minutes * 60, stop)
    timer.start()
    try:
        for line in output:
            message = json.loads(line)
            if "page" in message:
                progress(*message["page"])
            elif "error" in message:
                raise ExtractionError(message["error"])
            else:
                return [Unit(**unit) for unit in message["units"]]
    except json.JSONDecodeError:
        pass  # cut off in the middle of a line, so the process died
    finally:
        # Also reached when the job is cancelled from inside `progress`.
        timer.cancel()
        process.kill()
        output.close()
        process.wait()
    if timed_out.is_set():
        raise ExtractionError(
            "Reading this file took too long. Split it into smaller files and upload those."
        )
    logger.error("The process reading a %s file died with code %s", file_type, process.returncode)
    raise ExtractionError("This file could not be read. It may be damaged or too complex.")


def _prctl(option: int, value: int) -> None:
    import ctypes

    ctypes.CDLL(None).prctl(option, value, 0, 0, 0)


def hide_environment() -> None:
    """Stop other processes of the same user from reading this one's memory and environment in /proc."""
    if sys.platform == "linux":
        _prctl(PR_SET_DUMPABLE, 0)


def _restrict() -> None:
    if sys.platform != "linux":
        return
    import resource
    import signal

    _prctl(PR_SET_PDEATHSIG, signal.SIGKILL)
    memory = get_settings().extraction_memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main(path: str, file_type: str) -> None:
    _restrict()
    # Keep the real output for results. Anything a library prints goes to the log instead.
    results = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)

    def send(message: dict) -> None:
        results.write(json.dumps(message) + "\n")
        results.flush()

    try:
        units = extract(Path(path), file_type, lambda done, total: send({"page": [done, total]}))
    except ExtractionError as exc:
        send({"error": str(exc)})
    else:
        send({"units": [asdict(unit) for unit in units]})


if __name__ == "__main__":
    main(*sys.argv[1:])
