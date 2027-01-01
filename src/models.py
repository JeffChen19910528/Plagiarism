"""Plain data objects shared between layers. No third-party dependencies."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Paper:
    """One candidate paper, as returned by every searcher."""

    title: str
    abstract: str
    year: Optional[int]
    authors: str
    url: str
    source: str
