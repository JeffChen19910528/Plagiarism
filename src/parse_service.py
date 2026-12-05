"""Entry point used by the UI to turn an uploaded file into structured text."""

import json
import logging
import subprocess
import sys
import threading
from pathlib import Path

from src import config
from src.document_parser import DocumentError, grobid_parse, sniff_kind
from src.parse_worker import EXIT_MEMORY

_ROOT = Path(__file__).resolve().parent.parent
_SLOTS = threading.BoundedSemaphore(config.PARSE_WORKERS)
_log = logging.getLogger(__name__)


def parse_upload(data: bytes, filename: str, use_grobid: bool = False) -> dict:
    """Return {title, abstract, keywords, body, raw_text, parse_source}.

    The file is sent to the external GROBID service only when use_grobid is True.
    Raises DocumentError with a language-neutral code.
    """
    kind = sniff_kind(data, filename)
    if kind == "pdf" and use_grobid:
        result = grobid_parse(data)
        if result:
            return {**result, "parse_source": "GROBID"}
    return _run_worker(data, kind)


def _run_worker(data: bytes, kind: str) -> dict:
    if not _SLOTS.acquire(timeout=config.PARSE_QUEUE_TIMEOUT):
        raise DocumentError("busy")
    try:
        proc = subprocess.run(  # fixed argv, no shell
            [sys.executable, "-m", "src.parse_worker", kind],
            input=data, capture_output=True, cwd=_ROOT, timeout=config.PARSE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise DocumentError("timeout") from None
    finally:
        _SLOTS.release()

    if proc.returncode == EXIT_MEMORY:
        raise DocumentError("memory")
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        _log.error("parser worker exited %s: %s", proc.returncode,
                   proc.stderr[-2000:].decode("utf-8", "replace"))
        raise DocumentError("failed") from None
    if "error" in payload:
        _log.warning("parser rejected a document: %s", payload["error"])
        raise DocumentError(payload["error"])
    return payload["ok"]
