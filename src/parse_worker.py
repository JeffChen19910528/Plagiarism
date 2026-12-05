"""Isolated parser process:  python -m src.parse_worker <pdf|docx>

Reads the document from stdin and writes one JSON object to stdout.  Running
the parser out of process means a hostile or pathological file can only hang or
crash this worker (which the parent kills on timeout), never the web server,
and concurrent users are parsed on separate CPU cores.
"""

import json
import os
import sys
import threading
import time

from src import config

EXIT_MEMORY = 3


def _memory_watchdog() -> None:
    import psutil

    me = psutil.Process()
    limit = config.PARSE_MEMORY_MB * 1024 * 1024
    while True:
        if me.memory_info().rss > limit:
            os._exit(EXIT_MEMORY)
        time.sleep(0.1)


def main() -> None:
    out = sys.stdout
    sys.stdout = sys.stderr          # keep library chatter out of the JSON channel
    threading.Thread(target=_memory_watchdog, daemon=True).start()

    from src.document_parser import DocumentError, parse_document

    data = sys.stdin.buffer.read()
    try:
        payload = {"ok": parse_document(data, sys.argv[1])}
    except DocumentError as e:
        payload = {"error": e.code}
    except Exception as e:  # noqa: BLE001 - reported to the parent as a code
        print(f"parse failed: {type(e).__name__}: {e}", file=sys.stderr)
        payload = {"error": "failed"}
    out.write(json.dumps(payload))   # ASCII-only, safe with any console codec
    out.flush()


if __name__ == "__main__":
    main()
