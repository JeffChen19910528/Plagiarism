"""Academic Plagiarism Checker — main Streamlit application (UI only)."""

import hashlib

import streamlit as st

from src import config
from src.document_parser import DocumentError
from src.i18n import LANG_OPTIONS, t
from src.parse_service import parse_upload
from src.report import render_results, to_csv_bytes
from src.search_service import TIMEOUT_MESSAGE, run_search
from src.security import escape_markdown
from src.sources import SOURCE_CONFIGS
from src.text_processor import build_search_query

# ── Page config ────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Plagiarism Checker",
    page_icon="🔍",
    layout="wide",
)

# ── Language selection (top-level, persists in session_state) ─────────────────

if "lang" not in st.session_state:
    st.session_state["lang"] = "zh"

lang_display = {v: k for k, v in LANG_OPTIONS.items()}
selected_lang_name = st.selectbox(
    "🌐 " + t("lang_label", st.session_state["lang"]),
    options=list(LANG_OPTIONS.keys()),
    index=list(LANG_OPTIONS.values()).index(st.session_state["lang"]),
    key="lang_selector",
)
st.session_state["lang"] = LANG_OPTIONS[selected_lang_name]
lang = st.session_state["lang"]


# ── Sidebar ────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.title(t("sidebar_title", lang))

    st.subheader(t("sidebar_sources", lang))
    use_source: dict[str, bool] = {}
    for cfg in SOURCE_CONFIGS:
        help_text = t(f"src_{cfg.id}_help", lang) if cfg.has_help else None
        use_source[cfg.id] = st.checkbox(
            t(f"src_{cfg.id}", lang), value=True, help=help_text,
        )

    st.subheader(t("sidebar_limits", lang))
    limits: dict[str, int] = {}
    for cfg in SOURCE_CONFIGS:
        lo, hi, default = cfg.slider_range
        limits[cfg.id] = st.slider(t(f"limit_{cfg.id}", lang), lo, hi, default)

    st.subheader(t("sidebar_threshold", lang))
    threshold = st.slider(t("threshold_label", lang), 0, 100, 10)

    st.markdown("---")
    st.subheader(t("sidebar_apikey", lang))
    api_keys = {
        "semantic": st.text_input(
            t("apikey_label", lang), type="password", help=t("apikey_help", lang),
        ),
        "springer": st.text_input(
            t("apikey_springer_label", lang), type="password",
            help=t("apikey_springer_help", lang),
        ),
    }

    st.markdown("---")
    st.subheader(t("sidebar_privacy", lang))
    use_grobid = st.checkbox(t("grobid_label", lang), value=False, help=t("grobid_help", lang))

    st.markdown("---")
    st.caption(t("sidebar_version", lang))

# ── Main UI ────────────────────────────────────────────────────────────────────

st.title(t("app_title",    lang))
st.markdown(t("app_subtitle", lang))

col_upload, col_info = st.columns([2, 1])

with col_upload:
    uploaded_file = st.file_uploader(
        t("upload_label", lang),
        type=["pdf", "docx"],
        help=t("upload_help", lang),
    )

with col_info:
    st.info(t("info_sources", lang))

if not uploaded_file:
    st.stop()

# ── Parse document ─────────────────────────────────────────────────────────────

# Streamlit reruns this script on every interaction: parse each upload only once.
file_bytes = uploaded_file.getvalue()
doc_key = (hashlib.sha256(file_bytes).hexdigest(), uploaded_file.name.lower(), use_grobid)

if st.session_state.get("doc_key") != doc_key:
    with st.spinner(t("spinner_parse", lang)):
        try:
            st.session_state["parsed"] = parse_upload(file_bytes, uploaded_file.name, use_grobid)
        except DocumentError as e:
            st.error(t("err_parse", lang) + t(f"err_doc_{e.code}", lang, mb=config.MAX_UPLOAD_MB))
            st.stop()
    st.session_state["doc_key"] = doc_key

parsed       = st.session_state["parsed"]
raw_text     = parsed["raw_text"]
title        = parsed["title"]
abstract     = parsed["abstract"]
keywords     = parsed["keywords"]
body         = parsed["body"]
parse_source = parsed["parse_source"]

if len(raw_text.strip()) < 100:
    st.error(t("err_short", lang))
    st.stop()

source_text = f"{title} {abstract} {body}"
query       = build_search_query(title, keywords, abstract)

# ── Show parsed info ───────────────────────────────────────────────────────────

with st.expander(t("expander_parsed", lang), expanded=True):
    _source_badge = {
        "GROBID":  ("🤖", t("parse_src_grobid",  lang)),
        "Layout":  ("📐", t("parse_src_layout",  lang)),
        "Regex":   ("🔤", t("parse_src_regex",   lang)),
    }.get(parse_source, ("🔤", parse_source))
    st.caption(
        f"{t('parse_src_label', lang)} {_source_badge[0]} **{_source_badge[1]}**"
    )
    c1, c2 = st.columns([3, 1])
    with c1:
        st.markdown(f"{t('label_title',    lang)} {escape_markdown(title)}")
        st.markdown(f"{t('label_abstract', lang)} {escape_markdown(abstract[:400])}…")
    with c2:
        if keywords:
            st.markdown(t("label_keywords", lang))
            for kw in keywords:
                st.markdown(f"- {escape_markdown(kw)}")
        st.markdown(t("label_query", lang))
        st.code(query[:200], language=None)

# ── Search & compare ───────────────────────────────────────────────────────────

active_sources = [cfg for cfg in SOURCE_CONFIGS if use_source[cfg.id]]
# Results are kept for this session until the document or search settings change,
# so adjusting the threshold or downloading the report does not search again.
search_key = (doc_key, tuple((cfg.id, limits[cfg.id]) for cfg in active_sources))

if st.button(t("btn_start", lang), type="primary", use_container_width=True):
    if not active_sources:
        st.warning(t("warn_no_source", lang))
        st.stop()

    progress_bar = st.progress(0.0, text=t("progress_searching", lang))

    def _on_progress(source_name: str, count: int, fraction: float) -> None:
        progress_bar.progress(
            fraction,
            text=t("progress_fmt", lang, source=source_name, count=count, pct=fraction * 100),
        )

    st.session_state["report"] = run_search(
        active_sources, query, limits, api_keys, source_text, keywords, _on_progress,
    )
    st.session_state["search_key"] = search_key
    progress_bar.empty()

if st.session_state.get("search_key") != search_key:
    st.stop()

report = st.session_state["report"]
for source_id, message in report.errors.items():
    if message == TIMEOUT_MESSAGE:
        message = t("err_timeout", lang)
    st.warning(t(f"warn_{source_id}", lang) + escape_markdown(message))

# ── Results ────────────────────────────────────────────────────────────────────

filtered = [r for r in report.results if r.combined_score >= threshold]

st.markdown("---")
st.subheader(t("section_summary", lang))

tiers = [r.risk_tier for r in filtered]

m1, m2, m3, m4 = st.columns(4)
m1.metric(t("metric_total",  lang), len(filtered))
m2.metric(t("metric_high",   lang), tiers.count("high"))
m3.metric(t("metric_medium", lang), tiers.count("medium"))
m4.metric(t("metric_low",    lang), tiers.count("low"))

if not filtered:
    # Never report a clean result when some databases could not be queried.
    if report.errors:
        st.warning(t("no_results_partial", lang, threshold=threshold))
    else:
        st.success(t("no_results", lang, threshold=threshold))
else:
    st.subheader(t("section_list", lang))
    render_results(filtered, lang)

    st.download_button(
        t("btn_download", lang),
        data=to_csv_bytes(filtered, lang),
        file_name="plagiarism_report.csv",
        mime="text/csv",
    )
