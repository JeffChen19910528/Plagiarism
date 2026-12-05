"""Output-encoding and sanitising helpers for untrusted data.

Everything coming from an uploaded document or from a third-party search API
is untrusted and must pass through one of these before it is rendered,
exported or logged.
"""

import html
import re
from urllib.parse import urlsplit

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Tags only ("a < b" is kept).  No nested '<': linear even on thousands of stray '<'.
_MARKUP_RE = re.compile(r"<[/!?]?[A-Za-z\-][^<>]*>")
_MD_SPECIAL_RE = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|~$:])")
_SECRET_PARAM_RE = re.compile(r"(?i)((?:api_?key|key|token)=)[^&\s'\"]+")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "＝", "＋", "－", "＠")


def clean_text(value: object, limit: int) -> str:
    """Strip markup and control characters, collapse whitespace, truncate."""
    text = str(value or "")[: limit * 4]
    text = html.unescape(_MARKUP_RE.sub(" ", text))
    text = _CONTROL_RE.sub("", text)
    return " ".join(text.split())[:limit]


def safe_url(url: object) -> str:
    """Return the URL only if it is a plain http(s) link, otherwise ''."""
    text = str(url or "").strip()
    if len(text) > 2000 or _CONTROL_RE.search(text) or any(c.isspace() for c in text):
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    # Characters that could break out of a Markdown link target.
    for char, encoded in (("(", "%28"), (")", "%29"), ("<", "%3C"), (">", "%3E"),
                          ("[", "%5B"), ("]", "%5D"), ("`", "%60")):
        text = text.replace(char, encoded)
    return text


def escape_markdown(text: object) -> str:
    """Make a string render literally inside st.markdown / widget labels."""
    flat = " ".join(str(text or "").split())
    return _MD_SPECIAL_RE.sub(r"\\\1", flat)


def escape_html(text: object) -> str:
    return html.escape(str(text or ""), quote=True)


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection (CWE-1236)."""
    if isinstance(value, str) and value.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def redact(text: object, *secrets: str) -> str:
    """Remove API keys from error messages and log lines."""
    out = str(text)
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return _SECRET_PARAM_RE.sub(r"\1***", out)
