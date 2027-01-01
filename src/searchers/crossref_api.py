"""CrossRef REST client, used by the CrossRef and Springer searchers."""

import re
from dataclasses import dataclass
from typing import Generator, Optional

import requests

from src.searchers.common import join_authors

_BASE_URL = "https://api.crossref.org/works"
_MAILTO = "plagiarism-checker@example.com"  # CrossRef polite pool
_SELECT = "title,abstract,author,published,URL,DOI,container-title"


@dataclass(frozen=True)
class Work:
    title: str
    abstract: str
    year: Optional[int]
    authors: str
    url: str
    container: str


def fetch_works(
    query: str, rows: int, log_prefix: str, type_filter: str = "",
) -> Generator[Work, None, None]:
    """Yield works that carry a usable abstract (at least 30 characters)."""
    params = {"query": query, "rows": rows, "select": _SELECT, "mailto": _MAILTO}
    if type_filter:
        params["filter"] = type_filter

    try:
        resp = requests.get(_BASE_URL, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        print(f"{log_prefix} error: {e}")
        return

    for item in data.get("message", {}).get("items", []):
        # CrossRef wraps abstracts in JATS XML tags
        abstract = re.sub(r"<[^>]+>", " ", item.get("abstract") or "").strip()
        if len(abstract) < 30:
            continue

        doi = item.get("DOI")
        yield Work(
            title=(item.get("title") or [""])[0],
            abstract=abstract,
            year=_extract_year(item),
            authors=join_authors([
                f"{a.get('given', '')} {a.get('family', '')}".strip()
                for a in item.get("author") or []
            ]),
            url=item.get("URL") or (f"https://doi.org/{doi}" if doi else ""),
            container=(item.get("container-title") or [""])[0],
        )


def _extract_year(item: dict) -> Optional[int]:
    for key in ("published", "published-print", "published-online"):
        parts = item.get(key, {}).get("date-parts")
        if parts and parts[0]:
            return parts[0][0]
    return None
