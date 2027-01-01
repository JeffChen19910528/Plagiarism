import pytest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.fingerprint import FingerprintIndex, _fingerprint, _jaccard, _sentence_windows
from src.models import Paper
from src.parsing.pdf_text import _find_column_split
from src.search_service import search_sources
from src.similarity import SimilarityScorer, deduplicate, risk_tier_of
from src.sources import SourceConfig

SOURCE = (
    "Federated learning enables many clients to train a shared model without "
    "exchanging raw data. We study communication efficiency in this setting.\n\n"
    "Our method compresses gradients before upload. It reduces bandwidth cost "
    "while keeping accuracy close to the uncompressed baseline."
)
CANDIDATES = [
    SOURCE,
    "Federated learning enables many clients to train a shared model. "
    "Privacy is preserved. Gradients are compressed before upload. "
    "Bandwidth cost drops sharply in our experiments.",
    "A survey of medieval pottery found in northern Europe.",
    "the of and",
    "",
]


def _paper(title, abstract="", source="x"):
    return Paper(title=title, abstract=abstract, year=None, authors="", url="", source=source)


@pytest.mark.parametrize("candidate", CANDIDATES)
def test_tfidf_matches_sklearn(candidate):
    score = SimilarityScorer(SOURCE, []).score(_paper("t", candidate)).tfidf_score
    expected = 0.0
    if candidate:
        vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True)
        m = vec.fit_transform([SOURCE, candidate])
        expected = round(float(cosine_similarity(m[0:1], m[1:2])[0][0]) * 100, 1)
    assert score == expected


def test_paragraph_matches_equal_brute_force():
    candidate = CANDIDATES[1]
    windows = _sentence_windows(candidate)
    for seg in FingerprintIndex(SOURCE).compare(candidate).matched_segments:
        para_fp = _fingerprint(seg.source_paragraph)
        scores = [_jaccard(para_fp, _fingerprint(w)) for w in windows]
        assert seg.overlap_score == round(max(scores) * 100, 1)
        assert seg.candidate_snippet == windows[scores.index(max(scores))][:300]


def test_column_split():
    words = [{"x0": x} for x in (*range(50, 280, 5), *range(320, 550, 5))]
    assert 280 < _find_column_split(words, 600) < 320
    assert _find_column_split([{"x0": x} for x in range(0, 600, 3)], 600) is None


def test_deduplicate_keeps_first():
    papers = [_paper("Same ", source="a"), _paper("same", source="b"), _paper("other")]
    assert [p.source for p in deduplicate(papers)] == ["a", "x"]


def test_risk_tiers():
    assert [risk_tier_of(s) for s in (60, 59.9, 35, 34.9)] == ["high", "medium", "medium", "low"]


def test_search_keeps_source_order_and_partial_results():
    def ok(query, max_results):
        yield _paper("ok")

    def broken(query, max_results, api_key):
        yield _paper("partial")
        raise RuntimeError(api_key)

    sources = [
        SourceConfig(id="b", display_name="B", search=broken, slider_range=(1, 2, 1),
                     api_key_field="k"),
        SourceConfig(id="a", display_name="A", search=ok, slider_range=(1, 2, 1)),
    ]
    done = []
    outcomes = search_sources(sources, "q", {"a": 1, "b": 1}, {"k": "boom"}, done.append)
    assert [[p.title for p in o.papers] for o in outcomes] == [["partial"], ["ok"]]
    assert str(outcomes[0].error) == "boom" and outcomes[1].error is None
    assert len(done) == 2
