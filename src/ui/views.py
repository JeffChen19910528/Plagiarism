"""Main-area views: parsed paper info and comparison results."""

from collections import Counter

import streamlit as st

from src.i18n import t
from src.report import to_csv
from src.similarity import SimilarityResult

_STYLE = """
<style>
.risk-high   { color: #d32f2f; font-weight: bold; }
.risk-medium { color: #f57c00; font-weight: bold; }
.risk-low    { color: #388e3c; font-weight: bold; }
</style>
"""

_RISK_CSS_CLASS = {"high": "risk-high", "medium": "risk-medium", "low": "risk-low"}


def inject_style() -> None:
    st.markdown(_STYLE, unsafe_allow_html=True)


def render_parsed_info(parsed: dict, query: str, lang: str) -> None:
    title        = parsed["title"]
    abstract     = parsed["abstract"]
    keywords     = parsed["keywords"]
    parse_source = parsed["parse_source"]

    with st.expander(t("expander_parsed", lang), expanded=True):
        badge = {
            "GROBID":  ("🤖", t("parse_src_grobid",  lang)),
            "Layout":  ("📐", t("parse_src_layout",  lang)),
            "Regex":   ("🔤", t("parse_src_regex",   lang)),
        }.get(parse_source, ("🔤", parse_source))
        st.caption(
            f"{t('parse_src_label', lang)} {badge[0]} **{badge[1]}**"
        )
        c1, c2 = st.columns([3, 1])
        with c1:
            st.markdown(f"{t('label_title',    lang)} {title}")
            st.markdown(f"{t('label_abstract', lang)} {abstract[:400]}…")
        with c2:
            if keywords:
                st.markdown(t("label_keywords", lang))
                for kw in keywords:
                    st.markdown(f"- {kw}")
            st.markdown(t("label_query", lang))
            st.code(query[:200], language=None)


def render_results(filtered: list[SimilarityResult], threshold: int, lang: str) -> None:
    """Summary metrics, the result list and the CSV download."""
    st.markdown("---")
    st.subheader(t("section_summary", lang))

    tiers = Counter(r.risk_tier for r in filtered)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(t("metric_total",  lang), len(filtered))
    m2.metric(t("metric_high",   lang), tiers["high"])
    m3.metric(t("metric_medium", lang), tiers["medium"])
    m4.metric(t("metric_low",    lang), tiers["low"])

    if not filtered:
        st.success(t("no_results", lang, threshold=threshold))
        return

    st.subheader(t("section_list", lang))
    _render_result_list(filtered, lang)
    st.download_button(
        t("btn_download", lang),
        data=to_csv(filtered, lang),
        file_name="plagiarism_report.csv",
        mime="text/csv",
    )


def _render_result_list(results: list[SimilarityResult], lang: str) -> None:
    for i, r in enumerate(results, 1):
        risk_cls = _RISK_CSS_CLASS[r.risk_tier]
        risk_label = t(f"risk_{r.risk_tier}", lang)
        with st.expander(
            t("expander_result", lang,
              icon=r.risk_color, i=i, title=r.title[:90], score=r.combined_score),
            expanded=(r.risk_tier == "high"),
        ):
            c1, c2 = st.columns([2, 1])
            with c1:
                st.markdown(f"{t('label_author', lang)} {r.authors or t('unknown', lang)}")
                st.markdown(f"{t('label_year', lang)} {r.year or t('unknown', lang)}")
                if r.url:
                    st.markdown(f"{t('label_link', lang)} [{r.url}]({r.url})")
                st.markdown(f"{t('label_abstract2', lang)} {r.abstract[:400]}…")
                if r.matched_keywords:
                    kws = "`, `".join(r.matched_keywords)
                    st.markdown(f"{t('label_keywords2', lang)} `{kws}`")
            with c2:
                st.markdown(f"{t('label_source', lang)} `{r.source}`")
                st.markdown(
                    f"<span class='{risk_cls}'>"
                    f"{t('label_risk', lang)}{risk_label}</span>",
                    unsafe_allow_html=True,
                )
                st.metric(t("metric_combined", lang), f"{r.combined_score:.1f}%")
                st.metric(t("metric_tfidf",    lang), f"{r.tfidf_score:.1f}%")
                st.metric(t("metric_ngram",    lang), f"{r.fingerprint_score:.1f}%")
                st.metric(t("metric_keyword",  lang), f"{r.keyword_overlap:.1f}%")

            # ── Paragraph-level matches ───────────────────────────────────────
            if r.fingerprint.has_matches:
                st.markdown("---")
                st.markdown(t("section_paragraph", lang))
                for seg in r.fingerprint.matched_segments:
                    seg_color = (
                        "#ffebee" if seg.overlap_score >= 15 else
                        "#fff8e1" if seg.overlap_score >= 7  else
                        "#f1f8e9"
                    )
                    st.markdown(
                        f"""<div style="border-left:4px solid #888;padding:8px 12px;
                            margin:6px 0;background:{seg_color};border-radius:4px;
                            font-size:0.9em">
                        <b>{t('para_source', lang, n=seg.paragraph_index+1)}</b>
                        &nbsp;→&nbsp;
                        {t('para_overlap', lang)} <b>{seg.overlap_score:.1f}%</b><br>
                        <span style="color:#555">{seg.source_paragraph}</span><br><br>
                        <b>{t('para_candidate', lang)}</b><br>
                        <span style="color:#1a237e">{seg.candidate_snippet}</span>
                        </div>""",
                        unsafe_allow_html=True,
                    )
