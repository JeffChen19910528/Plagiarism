"""Search Springer Nature for journal articles and book chapters.

Uses the official Springer Metadata API when an API key is provided;
falls back to CrossRef filtered to the Springer DOI prefix (10.1007) otherwise.
Free API keys: https://dev.springernature.com/
"""

from typing import Generator

import requests

from src.models import Paper
from src.searchers.common import join_authors
from src.searchers.crossref_api import fetch_works

_SPRINGER_API_URL = "https://api.springer.com/metadata/json"


def search(
    query: str,
    max_results: int = 10,
    api_key: str = "",
) -> Generator[Paper, None, None]:
    """Yield combined journal-article and book-chapter results from Springer."""
    half = max(max_results // 2, 1)
    rest = max(max_results - half, 1)
    yield from _search_type(query, half, api_key, "Journal Article", "Springer Journal")
    yield from _search_type(query, rest, api_key, "Book Chapter",    "Springer Book")


def _search_type(
    query: str,
    max_results: int,
    api_key: str,
    content_type: str,
    source_label: str,
) -> Generator[Paper, None, None]:
    if api_key:
        yield from _via_springer_api(query, max_results, api_key, content_type, source_label)
    else:
        yield from _via_crossref(query, max_results, content_type, source_label)


# ── Springer Metadata API ──────────────────────────────────────────────────────

def _via_springer_api(
    query: str,
    max_results: int,
    api_key: str,
    content_type: str,
    source_label: str,
) -> Generator[Paper, None, None]:
    params = {
        "q":       f'{query} type:"{content_type}"',
        "p":       max_results,
        "api_key": api_key,
    }
    try:
        resp = requests.get(_SPRINGER_API_URL, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        print(f"[Springer API] {content_type} error: {e}")
        return

    for record in data.get("records", []):
        abstract = (record.get("abstract") or "").strip()
        if len(abstract) < 30:
            continue

        doi = record.get("doi") or ""
        url_entries = record.get("url") or []
        url = (
            f"https://doi.org/{doi}" if doi
            else (url_entries[0].get("value", "") if url_entries else "")
        )

        creators = record.get("creators") or []
        authors = join_authors([c.get("creator", "") for c in creators])

        pub_date = record.get("publicationDate") or ""
        year = int(pub_date[:4]) if len(pub_date) >= 4 and pub_date[:4].isdigit() else None

        yield Paper(
            title=record.get("title") or "",
            abstract=abstract,
            year=year,
            authors=authors,
            url=url,
            source=source_label,
        )


# ── CrossRef fallback (Springer DOI prefix 10.1007) ──────────────────────────

def _via_crossref(
    query: str,
    max_results: int,
    content_type: str,
    source_label: str,
) -> Generator[Paper, None, None]:
    crossref_type = "journal-article" if content_type == "Journal Article" else "book-chapter"
    works = fetch_works(
        query, max_results, f"[Springer/CrossRef] {content_type}",
        type_filter=f"prefix:10.1007,type:{crossref_type}",
    )
    for work in works:
        yield Paper(
            title=work.title,
            abstract=work.abstract,
            year=work.year,
            authors=work.authors,
            url=work.url,
            source=source_label,
        )
