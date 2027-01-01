"""Settings sidebar."""

from dataclasses import dataclass

import streamlit as st

from src.i18n import t
from src.sources import SOURCE_CONFIGS, SourceConfig


@dataclass(frozen=True)
class Settings:
    active_sources: list[SourceConfig]
    limits: dict[str, int]
    threshold: int
    api_keys: dict[str, str]


def render_sidebar(lang: str) -> Settings:
    with st.sidebar:
        st.title(t("sidebar_title", lang))

        st.subheader(t("sidebar_sources", lang))
        active_sources = []
        for cfg in SOURCE_CONFIGS:
            help_text = t(f"src_{cfg.id}_help", lang) if cfg.has_help else None
            if st.checkbox(t(f"src_{cfg.id}", lang), value=True, help=help_text):
                active_sources.append(cfg)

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
        st.caption(t("sidebar_version", lang))

    return Settings(active_sources, limits, threshold, api_keys)
