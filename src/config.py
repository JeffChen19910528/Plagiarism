"""Runtime limits. Every value can be overridden with an environment variable."""

import os


def _int(name: str, default: int) -> int:
    try:
        return max(int(os.environ.get(name, default)), 1)
    except ValueError:
        return default


# ── Upload / parsing limits (protect against oversized or hostile files) ──────
MAX_UPLOAD_MB        = _int("PC_MAX_UPLOAD_MB", 20)       # keep in sync with .streamlit/config.toml
MAX_PDF_PAGES        = _int("PC_MAX_PDF_PAGES", 40)
MAX_TEXT_CHARS       = _int("PC_MAX_TEXT_CHARS", 60_000)
MAX_DOCX_XML_MB      = _int("PC_MAX_DOCX_XML_MB", 30)     # uncompressed XML parts
MAX_DOCX_TOTAL_MB    = _int("PC_MAX_DOCX_TOTAL_MB", 200)  # uncompressed, everything
MAX_DOCX_MEMBERS     = _int("PC_MAX_DOCX_MEMBERS", 3000)

# ── Parser worker processes ───────────────────────────────────────────────────
PARSE_WORKERS        = _int("PC_PARSE_WORKERS", min(os.cpu_count() or 2, 6))
PARSE_TIMEOUT        = _int("PC_PARSE_TIMEOUT", 60)       # seconds per document
PARSE_QUEUE_TIMEOUT  = _int("PC_PARSE_QUEUE_TIMEOUT", 120)
PARSE_MEMORY_MB      = _int("PC_PARSE_MEMORY_MB", 1024)   # worker is killed above this

# ── Search ────────────────────────────────────────────────────────────────────
SEARCH_DEADLINE      = _int("PC_SEARCH_DEADLINE", 45)     # seconds for all sources together
MAX_RESPONSE_BYTES   = _int("PC_MAX_RESPONSE_MB", 5) * 1024 * 1024
MAX_TITLE_CHARS      = 500
MAX_ABSTRACT_CHARS   = 5000
MAX_KEYWORDS         = 20

# ── Optional GROBID service (OFF unless the user opts in) ─────────────────────
GROBID_URL = os.environ.get(
    "PC_GROBID_URL", "https://kermitt2-grobid.hf.space/api/processFulltextDocument"
)
GROBID_TIMEOUT = _int("PC_GROBID_TIMEOUT", 30)
