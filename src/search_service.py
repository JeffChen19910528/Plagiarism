"""Query several sources concurrently. Independent of any UI framework."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Optional

from src.models import Paper
from src.sources import SourceConfig


@dataclass
class SourceOutcome:
    source: SourceConfig
    papers: list[Paper] = field(default_factory=list)
    error: Optional[Exception] = None


def _run_source(source: SourceConfig, query: str, limit: int, api_keys: dict) -> SourceOutcome:
    outcome = SourceOutcome(source)
    kwargs = {"max_results": limit}
    if source.api_key_field:
        kwargs["api_key"] = api_keys[source.api_key_field]
    try:
        # append one by one: papers received before a failure are kept
        for paper in source.search(query, **kwargs):
            outcome.papers.append(paper)
    except Exception as e:
        outcome.error = e
    return outcome


def search_sources(
    sources: list[SourceConfig],
    query: str,
    limits: dict[str, int],
    api_keys: dict[str, str],
    on_source_done: Callable[[SourceOutcome], None] = lambda outcome: None,
) -> list[SourceOutcome]:
    """Search all sources in parallel.

    on_source_done is called on the caller's thread, in completion order.
    The returned list is in the order of `sources`, so that de-duplication and
    ranking ties do not depend on network timing.
    """
    if not sources:
        return []
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        futures = [
            pool.submit(_run_source, s, query, limits[s.id], api_keys) for s in sources
        ]
        for future in as_completed(futures):
            on_source_done(future.result())
        return [f.result() for f in futures]
