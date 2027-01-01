"""Two-document TF-IDF cosine similarity with a reusable source side.

Gives the same numbers as fitting sklearn's TfidfVectorizer(ngram_range=(1, 2),
stop_words="english", sublinear_tf=True) on [source, candidate], but tokenizes
the source once instead of once per candidate.
"""

import math
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer

_analyze = TfidfVectorizer(
    analyzer="word", ngram_range=(1, 2), stop_words="english",
).build_analyzer()

# Smoothed IDF over 2 documents: ln((1 + 2) / (1 + df)) + 1
_IDF_UNIQUE = math.log(3 / 2) + 1     # term in one document
_IDF_SHARED = 1.0                     # term in both


class TfidfReference:
    def __init__(self, source_text: str):
        self._weights = self._sublinear_tf(source_text)
        self._sum_squares = sum(w * w for w in self._weights.values())

    @staticmethod
    def _sublinear_tf(text: str) -> dict[str, float]:
        return {term: 1 + math.log(n) for term, n in Counter(_analyze(text)).items()}

    def similarity(self, candidate_text: str) -> float:
        """Return cosine similarity (0-100) between the source and a candidate."""
        candidate = self._sublinear_tf(candidate_text)
        shared = self._weights.keys() & candidate.keys()
        if not shared:
            return 0.0

        dot = sum(self._weights[t] * candidate[t] for t in shared) * _IDF_SHARED ** 2
        norm_source = self._norm_squared(self._weights, self._sum_squares, shared)
        norm_candidate = self._norm_squared(
            candidate, sum(w * w for w in candidate.values()), shared,
        )
        return round(dot / math.sqrt(norm_source * norm_candidate) * 100, 1)

    @staticmethod
    def _norm_squared(weights: dict, sum_squares: float, shared: set) -> float:
        shared_squares = sum(weights[t] ** 2 for t in shared)
        return (
            (sum_squares - shared_squares) * _IDF_UNIQUE ** 2
            + shared_squares * _IDF_SHARED ** 2
        )
