"""Rendering and export of results.  All values are encoded for their sink."""

import pandas as pd
import streamlit as st

from src.i18n import t
from src.security import csv_safe, escape_html, escape_markdown, safe_url
from src.similarity import SimilarityResult

_RISK_COLOR = {"high": "#d32f2f", "medium": "#f57c00", "low": "#388e3c"}


def _segment_html(seg, lang: str) -> str:
    color = (
        "#ffebee" if seg.overlap_score >= 15 else
        "#fff8e1" if seg.overlap_score >= 7  else
        "#f1f8e9"
    )
    return (
        f'<div style="border-left:4px solid #888;padding:8px 12px;margin:6px 0;'
        f'background:{color};color:#222;border-radius:4px;font-size:0.9em">'
        f'<b>{escape_html(t("para_source", lang, n=seg.paragraph_index + 1))}</b>'
        f'&nbsp;→&nbsp;{escape_html(t("para_overlap", lang))} <b>{seg.overlap_score:.1f}%</b><br>'
        f'<span style="color:#555">{escape_html(seg.source_paragraph)}</span><br><br>'
        f'<b>{escape_html(t("para_candidate", lang))}</b><br>'
        f'<span style="color:#1a237e">{escape_html(seg.candidate_snippet)}</span></div>'
    )


def render_results(results: list[SimilarityResult], lang: str) -> None:
    unknown = t("unknown", lang)
    for i, r in enumerate(results, 1):
        with st.expander(
            t("expander_result", lang, icon=r.risk_color, i=i,
              title=escape_markdown(r.title[:90]), score=r.combined_score),
            expanded=(r.combined_score >= 60),
        ):
            c1, c2 = st.columns([2, 1])
            with c1:
                st.markdown(f"{t('label_author', lang)} {escape_markdown(r.authors) or unknown}")
                st.markdown(f"{t('label_year', lang)} {r.year or unknown}")
                url = safe_url(r.url)
                if url:
                    st.markdown(f"{t('label_link', lang)} [{escape_markdown(url)}]({url})")
                st.markdown(f"{t('label_abstract2', lang)} {escape_markdown(r.abstract[:400])}…")
                if r.matched_keywords:
                    kws = ", ".join(escape_markdown(k) for k in r.matched_keywords)
                    st.markdown(f"{t('label_keywords2', lang)} {kws}")
            with c2:
                st.markdown(f"{t('label_source', lang)} {escape_markdown(r.source)}")
                st.html(
                    f'<span style="color:{_RISK_COLOR[r.risk_tier]};font-weight:bold">'
                    f'{escape_html(t("label_risk", lang) + t(f"risk_{r.risk_tier}", lang))}</span>'
                )
                st.metric(t("metric_combined", lang), f"{r.combined_score:.1f}%")
                st.metric(t("metric_tfidf",    lang), f"{r.tfidf_score:.1f}%")
                st.metric(t("metric_ngram",    lang), f"{r.fingerprint_score:.1f}%")
                st.metric(t("metric_keyword",  lang), f"{r.keyword_overlap:.1f}%")

            # ── Paragraph-level matches ───────────────────────────────────────
            if r.fingerprint.has_matches:
                st.markdown("---")
                st.markdown(t("section_paragraph", lang))
                st.html("".join(_segment_html(s, lang) for s in r.fingerprint.matched_segments))


def to_dataframe(results: list[SimilarityResult], lang: str) -> pd.DataFrame:
    rows = []
    for r in results:
        seg_summary = "; ".join(
            f"#{s.paragraph_index+1}({s.overlap_score:.1f}%)"
            for s in r.fingerprint.matched_segments
        )
        row = {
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
        }
        rows.append({k: csv_safe(v) for k, v in row.items()})
    return pd.DataFrame(rows)


def to_csv_bytes(results: list[SimilarityResult], lang: str) -> bytes:
    # The BOM makes Excel read Chinese / Japanese text correctly.
    return to_dataframe(results, lang).to_csv(index=False).encode("utf-8-sig")
