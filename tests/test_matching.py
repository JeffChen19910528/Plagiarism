"""The optimised scoring must equal the straightforward (slow) definition."""

import random
import unittest

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src import fingerprint as fp
from src.similarity import Scorer

_WORDS = ("privacy gradient federated model client server the of and a data network "
          "learning secure 聯邦 學習 隱私").split()


def _text(rng, sentences):
    return "".join(
        " ".join(rng.choice(_WORDS) for _ in range(rng.randint(3, 15)))
        + rng.choice([". ", ".\n", "! ", "\n\n", "。\n"])
        for _ in range(sentences)
    )


def _reference_segments(source, candidate):
    """Every (paragraph x window) pair, as the original implementation did."""
    windows = fp._sentence_windows(candidate)
    window_fps = [fp._fingerprint(w) for w in windows]
    matches = []
    for idx, para in enumerate(fp._split_paragraphs(source)):
        src = fp._fingerprint(para)
        best, snippet = 0.0, ""
        for window, wfp in zip(windows, window_fps):
            j = fp._jaccard(src, wfp)
            if j > best:
                best, snippet = j, window
        if src and best >= 0.01:
            matches.append((idx, round(best * 100, 1), snippet[:300]))
    matches.sort(key=lambda m: m[1], reverse=True)
    return matches[:5]


class EquivalenceTest(unittest.TestCase):
    def test_fingerprint_segments_match_reference(self):
        rng = random.Random(1)
        for _ in range(150):
            source, candidate = _text(rng, rng.randint(0, 30)), _text(rng, rng.randint(0, 12))
            got = fp.compute_fingerprint(source, candidate)
            self.assertEqual(
                [(m.paragraph_index, m.overlap_score, m.candidate_snippet)
                 for m in got.matched_segments],
                _reference_segments(source, candidate),
            )

    def test_tfidf_matches_sklearn(self):
        rng = random.Random(2)
        for _ in range(200):
            source, candidate = _text(rng, rng.randint(1, 20)), _text(rng, rng.randint(1, 10))
            try:
                m = TfidfVectorizer(ngram_range=(1, 2), stop_words="english",
                                    sublinear_tf=True).fit_transform([source, candidate])
                expected = round(float(cosine_similarity(m[0:1], m[1:2])[0][0]) * 100, 1)
            except ValueError:
                expected = 0.0
            got = Scorer(source, []).score(dict(
                title="t", url="", source="s", year=None, authors="", abstract=candidate))
            self.assertAlmostEqual(got.tfidf_score, expected, delta=0.1001)

    def test_winnow_matches_reference(self):
        rng = random.Random(3)
        for n in range(0, 40):
            h = [rng.randrange(100) for _ in range(n)]
            expected = set(h) if n < 4 else {min(h[i:i + 4]) for i in range(n - 3)}
            self.assertEqual(fp._winnow(h), expected)


if __name__ == "__main__":
    unittest.main()
