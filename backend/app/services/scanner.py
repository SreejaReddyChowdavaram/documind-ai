"""Virus scanning through ClamAV's network protocol. See https://docs.clamav.net/manual/Usage/Scanning.html"""

import logging
import socket
import struct
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)
BLOCK = 256 * 1024


class ScannerError(ServiceUnavailableError):
    """No verdict. The file stays in quarantine; it is never treated as clean."""

    code = "scanner_unavailable"

    def __init__(self) -> None:
        super().__init__(
            "The virus scanner isn't available, so this file hasn't been opened. Try again later."
        )


def enabled() -> bool:
    return get_settings().malware_scanner != "none"


def _ask(command: bytes, path: Path | None = None) -> str:
    settings = get_settings()
    try:
        # A large archive can take a while to scan, so the reply may be slow.
        with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=10) as connection:
            connection.settimeout(300)
            connection.sendall(b"z" + command + b"\0")
            if path:
                with path.open("rb") as source:
                    while block := source.read(BLOCK):
                        connection.sendall(struct.pack(">I", len(block)) + block)
                connection.sendall(struct.pack(">I", 0))
            reply = b""
            while not reply.endswith(b"\0") and (part := connection.recv(4096)):
                reply += part
    except OSError as exc:
        # Also what happens when a file is larger than StreamMaxLength in clamd.conf.
        logger.error("ClamAV could not be used: %s", type(exc).__name__)
        raise ScannerError from exc
    return reply.rstrip(b"\0").decode("utf8", "replace").strip()


def ping() -> str:
    """Return the scanner's version and signature date."""
    return _ask(b"VERSION")


def scan(path: Path) -> str | None:
    """Return the name of what was found, or None when the file is clean. Anything unclear is an error."""
    reply = _ask(b"INSTREAM", path)
    if reply == "stream: OK":
        return None
    if reply.startswith("stream: ") and reply.endswith(" FOUND"):
        return reply.removeprefix("stream: ").removesuffix(" FOUND")[:200]
    logger.error("ClamAV gave no verdict: %s", reply[:200])
    raise ScannerError
