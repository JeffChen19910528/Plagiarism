"""Tier 1: structured parsing through the public GROBID API (ML-based)."""

import xml.etree.ElementTree as ET
from typing import Optional

import requests


_GROBID_URL     = "https://kermitt2-grobid.hf.space/api/processFulltextDocument"
_GROBID_TIMEOUT = 30
_TEI_NS         = {"tei": "http://www.tei-c.org/ns/1.0"}


def parse_with_grobid(file_bytes: bytes) -> Optional[dict]:
    """Call public GROBID API; return structured dict or None."""
    try:
        resp = requests.post(
            _GROBID_URL,
            files={"input": ("paper.pdf", file_bytes, "application/pdf")},
            data={"consolidateHeader": "0"},
            timeout=_GROBID_TIMEOUT,
        )
    except Exception:
        return None

    if resp.status_code != 200:
        return None

    return _parse_tei(resp.text)


def _parse_tei(xml_text: str) -> Optional[dict]:
    """Extract title / abstract / keywords / body from GROBID TEI XML."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    ns = _TEI_NS

    # ── title ──────────────────────────────────────────────────────────────────
    title = ""
    for selector in (
        ".//tei:titleStmt/tei:title[@type='main']",
        ".//tei:titleStmt/tei:title[@level='a']",
        ".//tei:titleStmt/tei:title",
    ):
        el = root.find(selector, ns)
        if el is not None and el.text:
            title = el.text.strip()
            break

    # ── abstract ───────────────────────────────────────────────────────────────
    paras = root.findall(".//tei:profileDesc/tei:abstract//tei:p", ns)
    abstract = " ".join((p.text or "").strip() for p in paras).strip()
    if not abstract:
        ab = root.find(".//tei:profileDesc/tei:abstract", ns)
        if ab is not None:
            abstract = ET.tostring(ab, method="text", encoding="unicode").strip()

    # ── keywords ───────────────────────────────────────────────────────────────
    kw_els = root.findall(
        ".//tei:profileDesc/tei:textClass/tei:keywords/tei:term", ns
    )
    keywords = [k.text.strip() for k in kw_els if k.text and k.text.strip()]

    # ── body (first 4 000 chars of paragraph text) ────────────────────────────
    body_paras = root.findall(".//tei:text/tei:body//tei:p", ns)
    body = " ".join((p.text or "").strip() for p in body_paras)[:4000]

    if not title and not abstract:
        return None

    raw_text = f"{title}\n\n{abstract}\n\n{body}"
    return {
        "title":    title,
        "abstract": abstract,
        "keywords": keywords,
        "body":     body,
        "raw_text": raw_text,
    }
