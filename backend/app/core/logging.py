import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


# Shapes of keys and tokens that could arrive inside an error message from a library or a provider.
_SECRET = re.compile(
    r"""\bsk-[\w-]{8,} | \bAKIA[0-9A-Z]{16}\b | \bdm_[\w-]{20,} | \beyJ[\w-]+\.[\w-]+\.[\w-]+
    | (?<=[Bb]earer\ )[\w.~+/=-]{8,} | (?<=token=)[\w.~+/=-]{8,} | (?<=X-Amz-Signature=)\w+
    | (?<=://)[^\s/:@]*:[^\s/@]+(?=@)""",
    re.X,
)


class Redact(logging.Formatter):
    """Removes secrets from finished log lines, tracebacks included, whichever library wrote them."""

    def __init__(self, inner: logging.Formatter, secrets: list[str]):
        super().__init__()
        self.inner = inner
        known = "|".join(re.escape(s) for s in sorted(secrets, key=len, reverse=True))
        self.known = re.compile(known) if known else None

    def format(self, record: logging.LogRecord) -> str:
        line = self.inner.format(record)
        if self.known:
            line = self.known.sub("[redacted]", line)
        return _SECRET.sub("[redacted]", line)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_var.get(),
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(json_output: bool, secrets: list[str]) -> None:
    handler = logging.StreamHandler()
    plain = logging.Formatter("%(levelname)-7s %(name)s: %(message)s")
    handler.setFormatter(Redact(JsonFormatter() if json_output else plain, secrets))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    # These log full request URLs or every query at INFO.
    for noisy in ("httpx", "httpx2", "httpcore", "botocore", "fontTools"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
