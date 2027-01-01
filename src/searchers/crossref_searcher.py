"""Search CrossRef API (free, covers broad academic journals)."""

from typing import Generator

from src.models import Paper
from src.searchers.common import PUBLISHERS
from src.searchers.crossref_api import fetch_works


def search(query: str, max_results: int = 10, api_key: str = "") -> Generator[Paper, None, None]:
    # api_key is unused (CrossRef needs none) but kept so every searcher
    # shares one call signature for src/sources.py's uniform dispatch.
    for work in fetch_works(query, max_results, "[CrossRef] Request"):
        yield Paper(
            title=work.title,
            abstract=work.abstract,
            year=work.year,
            authors=work.authors,
            url=work.url,
            source=_detect_source(work.url, work.container),
        )


def _detect_source(url: str, container: str) -> str:
    url, container = url.lower(), container.lower()
    for prefix, label, keyword in PUBLISHERS:
        if prefix in url or keyword in container:
            return label
    return "CrossRef"
