"""Query every selected source concurrently and score the candidates.

Total latency is that of the slowest source (bounded by SEARCH_DEADLINE)
instead of the sum of all of them.  Network I/O happens in worker threads;
scoring and progress callbacks stay in the caller's thread, as Streamlit
requires.
"""

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from src import config
from src.security import clean_text, redact, safe_url
from src.similarity import Scorer, SimilarityResult, rank_results
from src.sources import SourceConfig

_log = logging.getLogger(__name__)
_DONE = object()
TIMEOUT_MESSAGE = "timeout"


@dataclass
class SearchReport:
    results: list[SimilarityResult] = field(default_factory=list)   # ranked, deduplicated
    errors: dict[str, str] = field(default_factory=dict)            # source id -> message


def sanitize_candidate(raw: dict) -> dict:
    """Third-party records are untrusted: normalise types, sizes and links."""
    year = raw.get("year")
    return {
        "title":    clean_text(raw.get("title"), config.MAX_TITLE_CHARS),
        "abstract": clean_text(raw.get("abstract"), config.MAX_ABSTRACT_CHARS),
        "authors":  clean_text(raw.get("authors"), config.MAX_TITLE_CHARS),
        "source":   clean_text(raw.get("source"), 80),
        "url":      safe_url(raw.get("url")),
        "year":     year if isinstance(year, int) else None,
    }


def run_search(
    sources: Iterable[SourceConfig],
    query: str,
    limits: dict[str, int],
    api_keys: dict[str, str],
    source_text: str,
    keywords: list[str],
    on_progress: Optional[Callable[[str, int, float], None]] = None,
    deadline: float = config.SEARCH_DEADLINE,
) -> SearchReport:
    """on_progress(source_display_name, papers_so_far, fraction_complete)."""
    sources = list(sources)
    report = SearchReport()
    if not sources:
        return report

    events: queue.Queue = queue.Queue()
    stop = threading.Event()

    def worker(cfg: SourceConfig) -> None:
        key = api_keys.get(cfg.api_key_field, "") if cfg.api_key_field else ""
        kwargs = {"max_results": limits[cfg.id]}
        if cfg.api_key_field:
            kwargs["api_key"] = key
        try:
            for raw in cfg.search(query, **kwargs):
                if stop.is_set():
                    break
                events.put((cfg, raw, None))
        except Exception as e:  # noqa: BLE001 - one source must not break the rest
            message = redact(e, key)[:300]
            _log.warning("source %s failed: %s", cfg.id, message)
            events.put((cfg, None, message))
        finally:
            events.put((cfg, _DONE, None))

    for cfg in sources:
        threading.Thread(target=worker, args=(cfg,), daemon=True).start()

    scorer = Scorer(source_text, keywords)
    total = max(sum(limits[cfg.id] for cfg in sources), 1)
    found: dict[str, list[SimilarityResult]] = {cfg.id: [] for cfg in sources}
    seen: dict[str, SimilarityResult] = {}
    pending = {cfg.id for cfg in sources}
    end = time.monotonic() + deadline
    count = 0

    while pending:
        try:
            cfg, raw, error = events.get(timeout=max(end - time.monotonic(), 0))
        except queue.Empty:
            break
        if raw is _DONE:
            pending.discard(cfg.id)
        elif error is not None:
            report.errors[cfg.id] = error
        else:
            candidate = sanitize_candidate(raw)
            count += 1
            key = candidate["title"].lower()[:80]
            # Score each distinct paper once, however many sources return it.
            result = seen.get(key)
            if result is None:
                try:
                    result = seen[key] = scorer.score(candidate)
                except Exception:  # noqa: BLE001
                    _log.exception("could not score a candidate from %s", cfg.id)
                    continue
                found[cfg.id].append(result)
            if on_progress:
                on_progress(cfg.display_name, count, min(count / total, 1.0))
        if time.monotonic() >= end:
            break

    stop.set()
    for source_id in pending:
        report.errors.setdefault(source_id, TIMEOUT_MESSAGE)
    # Concatenate in registry order so equal scores rank the same on every run.
    report.results = rank_results([r for cfg in sources for r in found[cfg.id]])
    return report
