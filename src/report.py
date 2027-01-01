"""Turn results into the downloadable report."""

import pandas as pd

from src.i18n import t
from src.similarity import SimilarityResult


def to_dataframe(results: list[SimilarityResult], lang: str) -> pd.DataFrame:
    rows = []
    for r in results:
        seg_summary = "; ".join(
            f"#{s.paragraph_index+1}({s.overlap_score:.1f}%)"
            for s in r.fingerprint.matched_segments
        )
        rows.append({
            t("metric_combined", lang):  r.combined_score,
            t("metric_tfidf",    lang):  r.tfidf_score,
            t("metric_ngram",    lang):  r.fingerprint_score,
            t("metric_keyword",  lang):  r.keyword_overlap,
            "Matched Paragraphs":        seg_summary,
            "Title":                     r.title,
            "Authors":                   r.authors,
            "Year":                      r.year,
            "Source":                    r.source,
            "URL":                       r.url,
            "Abstract":                  r.abstract[:300],
        })
    return pd.DataFrame(rows)


def to_csv(results: list[SimilarityResult], lang: str) -> str:
    return to_dataframe(results, lang).to_csv(index=False, encoding="utf-8-sig")
