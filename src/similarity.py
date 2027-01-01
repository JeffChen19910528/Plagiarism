"""Score candidate papers against the uploaded paper."""

from dataclasses import dataclass, field
from typing import Iterable, Optional

from src.fingerprint import FingerprintIndex, FingerprintResult
from src.models import Paper
from src.tfidf import TfidfReference

# Combined-score boundaries of the risk tiers
HIGH_RISK_SCORE = 60
MEDIUM_RISK_SCORE = 35


def risk_tier_of(score: float) -> str:
    """Language-neutral risk bucket: 'high' | 'medium' | 'low'.

    Callers translate this via i18n (t(f"risk_{tier}", lang)).
    """
    if score >= HIGH_RISK_SCORE:
        return "high"
    if score >= MEDIUM_RISK_SCORE:
        return "medium"
    return "low"


@dataclass
class SimilarityResult:
    title: str
    url: str
    source: str
    year: Optional[int]
    authors: str
    abstract: str
    tfidf_score: float             # 0-100
    keyword_overlap: float         # 0-100
    fingerprint_score: float       # 0-100  (Winnowing n-gram)
    combined_score: float          # weighted combination
    matched_keywords: list[str]
    fingerprint: FingerprintResult = field(default_factory=lambda: FingerprintResult(0.0))

    @property
    def risk_tier(self) -> str:
        return risk_tier_of(self.combined_score)

    @property
    def risk_color(self) -> str:
        return {"high": "🔴", "medium": "🟡", "low": "🟢"}[self.risk_tier]


def compute_keyword_overlap(
    candidate_text: str, keywords: list[str]
) -> tuple[float, list[str]]:
    """Return (overlap_score 0-100, list_of_matched_keywords)."""
    if not keywords:
        return 0.0, []

    cand_lower = candidate_text.lower()
    matched = [kw for kw in keywords if kw.lower() in cand_lower]
    score = (len(matched) / len(keywords)) * 100
    return round(score, 1), matched


def compute_combined_score(tfidf: float, keyword: float, fingerprint: float) -> float:
    """Weighted score: 45% TF-IDF + 20% keyword + 35% n-gram fingerprint."""
    return round(0.45 * tfidf + 0.20 * keyword + 0.35 * fingerprint, 1)


class SimilarityScorer:
    """Holds everything derived from the uploaded paper, so that it is computed
    once per search rather than once per candidate."""

    def __init__(self, source_text: str, keywords: list[str]):
        self._keywords = keywords
        self._tfidf = TfidfReference(source_text)
        self._fingerprints = FingerprintIndex(source_text)

    def score(self, paper: Paper) -> SimilarityResult:
        tfidf = self._tfidf.similarity(paper.abstract)
        keyword_score, matched = compute_keyword_overlap(paper.abstract, self._keywords)
        fp_result = self._fingerprints.compare(paper.abstract)

        return SimilarityResult(
            title=paper.title,
            url=paper.url,
            source=paper.source,
            year=paper.year,
            authors=paper.authors,
            abstract=paper.abstract,
            tfidf_score=tfidf,
            keyword_overlap=keyword_score,
            fingerprint_score=fp_result.score,
            combined_score=compute_combined_score(tfidf, keyword_score, fp_result.score),
            matched_keywords=matched,
            fingerprint=fp_result,
        )


def deduplicate(papers: Iterable[Paper]) -> list[Paper]:
    """Keep the first paper for each title (case-insensitive, first 80 chars)."""
    unique: dict[str, Paper] = {}
    for paper in papers:
        unique.setdefault(paper.title.strip().lower()[:80], paper)
    return list(unique.values())


def rank_results(results: list[SimilarityResult]) -> list[SimilarityResult]:
    return sorted(results, key=lambda r: r.combined_score, reverse=True)
