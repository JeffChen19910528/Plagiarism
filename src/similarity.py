"""Compute text similarity between the uploaded paper and candidate papers."""

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from sklearn.feature_extraction.text import TfidfVectorizer

from src.fingerprint import FingerprintResult, SourceFingerprint

_ANALYZE = TfidfVectorizer(
    analyzer="word", ngram_range=(1, 2), stop_words="english",
).build_analyzer()

# Smoothed IDF over a two-document corpus: ln((1 + 2) / (1 + df)) + 1
_IDF_UNIQUE_SQ = (math.log(1.5) + 1.0) ** 2   # term in one document
_IDF_SHARED_SQ = 1.0                          # term in both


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
        """Language-neutral risk bucket: 'high' | 'medium' | 'low'.

        Callers translate this via i18n (t(f"risk_{risk_tier}", lang)) instead
        of relying on a hardcoded display string, so the tier stays valid
        across languages.
        """
        if self.combined_score >= 60:
            return "high"
        if self.combined_score >= 35:
            return "medium"
        return "low"

    @property
    def risk_color(self) -> str:
        return {"high": "🔴", "medium": "🟡", "low": "🟢"}[self.risk_tier]


class _TfVector:
    """Sub-linear term weights of one document plus their sum of squares."""

    def __init__(self, text: str):
        self.weights = {t: 1.0 + math.log(n) for t, n in Counter(_ANALYZE(text)).items()}
        self.sum_sq = sum(w * w for w in self.weights.values())


def _cosine(source: _TfVector, candidate: _TfVector) -> float:
    """Same value as fitting TfidfVectorizer(sublinear_tf=True) on the pair,
    but costs O(candidate terms) because the source side is pre-computed."""
    dot = src_shared = cand_shared = 0.0
    for term, wc in candidate.weights.items():
        ws = source.weights.get(term)
        if ws is not None:
            dot += ws * wc
            src_shared += ws * ws
            cand_shared += wc * wc
    if not dot:
        return 0.0
    shrink = _IDF_UNIQUE_SQ - _IDF_SHARED_SQ
    src_norm_sq = source.sum_sq * _IDF_UNIQUE_SQ - src_shared * shrink
    cand_norm_sq = candidate.sum_sq * _IDF_UNIQUE_SQ - cand_shared * shrink
    return dot / math.sqrt(src_norm_sq * cand_norm_sq)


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


class Scorer:
    """Analyses the uploaded paper once, then scores any number of candidates."""

    def __init__(self, source_text: str, keywords: list[str]):
        self.keywords = keywords
        self._tf = _TfVector(source_text)
        self._fingerprint = SourceFingerprint(source_text)

    def score(self, candidate: dict) -> SimilarityResult:
        abstract = candidate["abstract"]
        tfidf = round(_cosine(self._tf, _TfVector(abstract)) * 100, 1)
        keyword_score, matched = compute_keyword_overlap(abstract, self.keywords)
        fp = self._fingerprint.compare(abstract)
        return SimilarityResult(
            title=candidate["title"],
            url=candidate["url"],
            source=candidate["source"],
            year=candidate["year"],
            authors=candidate["authors"],
            abstract=abstract,
            tfidf_score=tfidf,
            keyword_overlap=keyword_score,
            fingerprint_score=fp.score,
            combined_score=compute_combined_score(tfidf, keyword_score, fp.score),
            matched_keywords=matched,
            fingerprint=fp,
        )


def rank_results(results: list[SimilarityResult]) -> list[SimilarityResult]:
    return sorted(results, key=lambda r: r.combined_score, reverse=True)
