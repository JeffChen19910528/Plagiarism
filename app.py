"""Academic Plagiarism Checker — main Streamlit application.

Wires the layers together:
  document_parser -> search_service -> similarity -> ui
"""

import streamlit as st

from src.document_parser import parse_paper
from src.i18n import LANG_OPTIONS, t
from src.search_service import SourceOutcome, search_sources
from src.similarity import SimilarityScorer, deduplicate, rank_results
from src.text_processor import build_search_query
from src.ui.sidebar import Settings, render_sidebar
from src.ui.views import inject_style, render_parsed_info, render_results


# Streamlit re-runs this script on every interaction; cache so that an unchanged
# upload is not parsed (and sent to GROBID) again each time.
@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def parse_cached(file_bytes: bytes, filename: str) -> dict:
    return parse_paper(file_bytes, filename)


def select_language() -> str:
    current = st.session_state.setdefault("lang", "zh")
    name = st.selectbox(
        "🌐 " + t("lang_label", current),
        options=list(LANG_OPTIONS.keys()),
        index=list(LANG_OPTIONS.values()).index(current),
        key="lang_selector",
    )
    st.session_state["lang"] = LANG_OPTIONS[name]
    return st.session_state["lang"]


def load_paper(lang: str) -> dict:
    """Upload and parse the paper; stops the script until that succeeds."""
    col_upload, col_info = st.columns([2, 1])
    with col_upload:
        uploaded_file = st.file_uploader(
            t("upload_label", lang),
            type=["pdf", "docx", "doc"],
            help=t("upload_help", lang),
        )
    with col_info:
        st.info(t("info_sources", lang))

    if not uploaded_file:
        st.stop()

    with st.spinner(t("spinner_parse", lang)):
        try:
            parsed = parse_cached(uploaded_file.getvalue(), uploaded_file.name)
        except Exception as e:
            st.error(t("err_parse", lang) + str(e))
            st.stop()

    if len(parsed["raw_text"].strip()) < 100:
        st.error(t("err_short", lang))
        st.stop()
    return parsed


def search_with_progress(query: str, settings: Settings, lang: str) -> list[SourceOutcome]:
    sources = settings.active_sources
    total = max(sum(settings.limits[s.id] for s in sources), 1)
    progress_bar = st.progress(0.0, text=t("progress_searching", lang))
    status_holder = st.empty()

    pending = {s.id: t(f"status_{s.id}", lang) for s in sources}
    status_holder.info("  \n".join(pending.values()))
    done = 0

    def on_source_done(outcome: SourceOutcome) -> None:
        nonlocal done
        done += len(outcome.papers)
        del pending[outcome.source.id]
        if pending:
            status_holder.info("  \n".join(pending.values()))
        if outcome.error:
            st.warning(t(f"warn_{outcome.source.id}", lang) + str(outcome.error))
        pct = min(done / total, 1.0)
        progress_bar.progress(
            pct,
            text=t("progress_fmt", lang,
                   source=outcome.source.display_name, count=done, pct=pct * 100),
        )

    outcomes = search_sources(
        sources, query, settings.limits, settings.api_keys, on_source_done,
    )
    progress_bar.progress(1.0, text="100%")
    status_holder.empty()
    return outcomes


def main() -> None:
    st.set_page_config(page_title="Plagiarism Checker", page_icon="🔍", layout="wide")
    inject_style()
    lang = select_language()
    settings = render_sidebar(lang)

    st.title(t("app_title", lang))
    st.markdown(t("app_subtitle", lang))

    parsed = load_paper(lang)
    query = build_search_query(parsed["title"], parsed["keywords"], parsed["abstract"])
    render_parsed_info(parsed, query, lang)

    if not st.button(t("btn_start", lang), type="primary", use_container_width=True):
        return
    if not settings.active_sources:
        st.warning(t("warn_no_source", lang))
        return

    outcomes = search_with_progress(query, settings, lang)

    scorer = SimilarityScorer(
        f"{parsed['title']} {parsed['abstract']} {parsed['body']}", parsed["keywords"],
    )
    papers = deduplicate(p for outcome in outcomes for p in outcome.papers)
    ranked = rank_results([scorer.score(p) for p in papers])
    filtered = [r for r in ranked if r.combined_score >= settings.threshold]
    render_results(filtered, settings.threshold, lang)


main()
