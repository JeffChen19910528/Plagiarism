"""Search Google Scholar via the `scholarly` library (no API key required)."""

import time
from typing import Generator

from src.searchers.http import SearchError


def search(query: str, max_results: int = 10, api_key: str = "") -> Generator[dict, None, None]:
    """Yield paper dicts from Google Scholar.

    Note: scholarly scrapes Google Scholar and may be rate-limited.
    If it fails, SearchError is raised so the UI can say so.

    api_key is unused (Google Scholar needs none) but kept so every searcher
    shares one call signature for src/sources.py's uniform dispatch.
    """
    try:
        from scholarly import scholarly as _scholarly
    except ImportError as e:
        raise SearchError(f"scholarly could not be imported: {e}") from None

    try:
        search_gen = _scholarly.search_pubs(query)
        count = 0
        while count < max_results:
            try:
                pub = next(search_gen)
            except StopIteration:
                break

            bib      = pub.get("bib", {})
            title    = bib.get("title", "").strip()
            abstract = bib.get("abstract", "").strip()

            if not title or len(title) < 5:
                continue

            # Google Scholar often omits abstract — still include for title matching
            if not abstract:
                abstract = title  # use title as minimal text for similarity

            authors_raw = bib.get("author", [])
            if isinstance(authors_raw, list):
                authors = ", ".join(str(a) for a in authors_raw[:3])
                if len(authors_raw) > 3:
                    authors += " et al."
            else:
                authors = str(authors_raw)

            year = bib.get("pub_year")
            try:
                year = int(year) if year else None
            except (ValueError, TypeError):
                year = None

            url = (
                pub.get("pub_url")
                or pub.get("eprint_url")
                or ""
            )

            yield {
                "title": title,
                "abstract": abstract,
                "year": year,
                "authors": authors,
                "url": url,
                "source": "Google Scholar",
            }
            count += 1

            # Brief pause to reduce chance of being blocked
            if count < max_results:
                time.sleep(0.5)

    except Exception as e:  # noqa: BLE001 - scholarly raises many types
        err = f"{type(e).__name__}: {e}"
        if "MaxTriesExceeded" in err or "Captcha" in err or "bot" in err.lower():
            raise SearchError("rate limited or CAPTCHA triggered; try again later") from None
        raise SearchError(err[:200]) from None
