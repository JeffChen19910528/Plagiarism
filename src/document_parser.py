"""PDF / DOCX text extraction with three-tier structured parsing.

Parsing priority for PDF:
  1. GROBID API  — ML-based, opt-in because it uploads the file to a third party
  2. Font-size layout analysis — pdfplumber char-level font data
  3. Regex heuristics — fallback (also used for DOCX)

Every path is bounded (pages, characters, archive size) because the input is an
arbitrary user-supplied file.
"""

import io
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Optional

import requests
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from src import config
from src.text_processor import (
    extract_abstract, extract_body, extract_keywords, extract_title,
)


class DocumentError(Exception):
    """Rejected or unparseable upload; `code` maps to the i18n key err_doc_<code>."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def sniff_kind(data: bytes, filename: str) -> str:
    """Validate size, extension and magic bytes; return 'pdf' or 'docx'."""
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise DocumentError("too_large")
    suffix = Path(filename.lower()).suffix
    if suffix == ".pdf" and b"%PDF-" in data[:1024]:
        return "pdf"
    if suffix == ".docx" and data[:4] == b"PK\x03\x04":
        return "docx"
    raise DocumentError("bad_type")


# ── GROBID ─────────────────────────────────────────────────────────────────────

_TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}


def grobid_parse(file_bytes: bytes) -> Optional[dict]:
    """Upload the PDF to the configured GROBID service; return dict or None."""
    try:
        with requests.post(
            config.GROBID_URL,
            files={"input": ("paper.pdf", file_bytes, "application/pdf")},
            data={"consolidateHeader": "0"},
            timeout=config.GROBID_TIMEOUT,
            allow_redirects=False,
            stream=True,
        ) as resp:
            if resp.status_code != 200:
                return None
            body = bytearray()
            for chunk in resp.iter_content(65536):
                body += chunk
                if len(body) > config.MAX_RESPONSE_BYTES:
                    return None
    except requests.RequestException:
        return None

    return _parse_tei(body.decode("utf-8", "replace"))


def _parse_tei(xml_text: str) -> Optional[dict]:
    """Extract title / abstract / keywords / body from GROBID TEI XML."""
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, DefusedXmlException, ValueError):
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
    abstract = " ".join("".join(p.itertext()).strip() for p in paras).strip()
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
    body = " ".join("".join(p.itertext()).strip() for p in body_paras)[:4000]

    if not title and not abstract:
        return None

    raw_text = f"{title}\n\n{abstract}\n\n{body}"
    return {
        "title":    title[:config.MAX_TITLE_CHARS],
        "abstract": abstract[:config.MAX_ABSTRACT_CHARS],
        "keywords": [k[:60] for k in keywords[:config.MAX_KEYWORDS]],
        "body":     body,
        "raw_text": raw_text[:config.MAX_TEXT_CHARS],
    }


# ── PDF (single bounded pass shared by layout and regex parsing) ───────────────

def _parse_pdf(file_bytes: bytes) -> dict:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        pages = pdf.pages[:config.MAX_PDF_PAGES]
        if not pages:
            raise DocumentError("failed")

        try:
            font_title = _detect_title_by_font(pages[0].chars, pages[0].height)
        except Exception:  # noqa: BLE001 - layout analysis is best-effort
            font_title = ""

        full_text = _extract_text_from_pages(pages)

    if font_title and full_text.strip():
        return _structured(full_text, font_title, "Layout")
    return _structured(full_text, extract_title(full_text), "Regex")


def _extract_text_from_pages(pages) -> str:
    """Column-aware text of the leading pages, stopping once enough is collected.

    Only title, abstract, keywords and the first 4 000 body characters are
    compared, so decoding hundreds of further pages is wasted work.
    """
    parts: list[str] = []
    total = 0
    for page in pages:
        try:
            text = _extract_page_text_smart(page)
        except Exception:  # noqa: BLE001 - fall back to basic extraction
            text = page.extract_text() or ""
        page.close()                      # release pdfplumber's per-page cache
        if text:
            parts.append(text)
            total += len(text)
        if total >= config.MAX_TEXT_CHARS:
            break
    return _join_hyphens("\n".join(parts))[:config.MAX_TEXT_CHARS]


def _structured(text: str, title: str, parse_source: str) -> dict:
    return {
        "raw_text":     text,
        "title":        title[:config.MAX_TITLE_CHARS],
        "abstract":     extract_abstract(text)[:config.MAX_ABSTRACT_CHARS],
        "keywords":     extract_keywords(text)[:config.MAX_KEYWORDS],
        "body":         extract_body(text),
        "parse_source": parse_source,
    }


def _extract_page_text_smart(page) -> str:
    """Column-aware single-page text extraction.

    Uses within_bbox for each region so pdfplumber reconstructs word spacing
    correctly.  Column detection uses only the body area (below top 25 %) to
    avoid full-width title/author lines masking the gutter.

    Full-width header rows (title / authors / affiliations) are identified by
    finding words whose x-span crosses the gutter (x0 < split_x, x1 > split_x).
    The last such row marks the boundary between the full-width section and the
    two-column body.
    """
    pw, ph = page.width, page.height
    hdr_cut = ph * 0.05    # skip running page header band
    col_cut = ph * 0.25    # use body area only for column-gap detection

    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return page.extract_text() or ""

    col_words = [w for w in words if w["top"] > col_cut]
    split_x   = _find_column_split(col_words, pw)

    if split_x is None:
        return page.within_bbox((0, hdr_cut, pw, ph)).extract_text() or ""

    # Gutter-crossing words span full width — find the lowest one to locate
    # where the full-width header ends and two-column body begins.
    tol = pw * 0.01
    crossing = [w for w in words if w["x0"] < split_x and w["x1"] > split_x + tol]
    hdr_bottom = max((w["bottom"] for w in crossing), default=hdr_cut)
    hdr_bottom = max(hdr_bottom, hdr_cut)

    parts: list[str] = []
    if hdr_bottom > hdr_cut + 1:
        hdr = page.within_bbox((0, hdr_cut, pw, hdr_bottom)).extract_text() or ""
        if hdr:
            parts.append(hdr)

    # Pad the left bbox so characters that overhang split_x are included.
    # Typical two-column gutter is 10-15 pt; 1.5 % of page width stays within it.
    pad = pw * 0.015   # ~9 pt; right-column x0 starts ≥12 pt past split_x
    left  = page.within_bbox((0,           hdr_bottom, split_x + pad, ph)).extract_text(x_tolerance=1) or ""
    right = page.within_bbox((split_x + pad, hdr_bottom, pw,          ph)).extract_text(x_tolerance=1) or ""
    parts.extend(filter(None, [left, right]))
    return "\n".join(parts)


def _find_column_split(words: list, page_width: float) -> Optional[float]:
    """Return the x-coordinate of the column gap, or None if single-column.

    Counts word STARTS (x0) per band rather than overlap coverage — the gutter
    between two columns has near-zero word starts even though words from both
    columns physically overlap the gutter zone.
    """
    if not words:
        return None

    lo, hi = page_width * 0.30, page_width * 0.70
    bw     = page_width * 0.02          # narrow band matches typical ~12pt gutter
    step   = bw / 2
    bands: list[tuple[float, int]] = []

    x = lo
    while x < hi:
        count = sum(1 for w in words if x <= w["x0"] < x + bw)
        bands.append((x + bw / 2, count))
        x += step

    if not bands:
        return None

    max_count = max(c for _, c in bands)
    min_x, min_count = min(bands, key=lambda t: t[1])

    # Require the gap to be very sparse (< 10 % of busiest band)
    if max_count == 0 or min_count / max_count >= 0.10:
        return None

    return min_x


def _join_hyphens(text: str) -> str:
    """Join words split across lines with a trailing hyphen (column-layout artefact).

    "cross-\\nchan" → "cross-chan"  (preserves compound-word hyphen)
    """
    return re.sub(r"(\w)-\n(\w)", r"\1-\2", text)


def _detect_title_by_font(chars: list, page_height: float) -> str:
    """Return the title by finding the largest-font multi-character lines.

    Two common artefacts are handled:
    * Running page headers (e.g. 'IEEETRANSACTIONS 1') — excluded via an 8 %
      page-height cutoff at the top.
    * Drop caps (e.g. the oversized 'A' that opens the Introduction in IEEE
      Transactions) — excluded by requiring candidate lines to be ≥ 3 characters.

    If the very largest font size belongs only to a drop cap, the algorithm
    automatically falls through to the next-largest size and picks up the title.
    """
    if not chars:
        return ""

    header_cutoff = page_height * 0.05   # running headers sit above ~5 % height
    content_chars = [c for c in chars if c.get("top", 0) > header_cutoff]
    if not content_chars:
        return ""

    # Group into lines by rounded y-coordinate (2 pt tolerance)
    buckets: dict = defaultdict(list)
    for c in content_chars:
        key = round(c.get("top", 0) / 2) * 2
        buckets[key].append(c)

    lines = []
    for top_key in sorted(buckets):
        lc = sorted(buckets[top_key], key=lambda c: c.get("x0", 0))
        sizes = [c.get("size", 0) for c in lc if c.get("size", 0) > 0]
        avg_size = sum(sizes) / len(sizes) if sizes else 10
        # Insert a space whenever the horizontal gap between chars > 20 % of font size
        parts: list[str] = []
        prev_x1: Optional[float] = None
        for c in lc:
            x0 = c.get("x0", 0)
            if prev_x1 is not None and x0 - prev_x1 > avg_size * 0.20:
                parts.append(" ")
            parts.append(c["text"])
            prev_x1 = c.get("x1", x0)
        text = "".join(parts).strip()
        if not text:
            continue
        lines.append({"top": top_key, "text": text, "size": avg_size})

    if not lines:
        return ""

    sorted_lines = sorted(lines, key=lambda l: l["top"])

    # Try each distinct font size from largest to smallest.
    # Drop caps have the largest size but are ≤ 2 chars; the real title comes next.
    unique_sizes = sorted(
        {l["size"] for l in lines if l["size"] > 0}, reverse=True
    )

    for target_size in unique_sizes:
        threshold = target_size * 0.85
        title_parts: list[str] = []
        last_top: Optional[float] = None

        for line in sorted_lines:
            if line["size"] >= threshold:
                text = line["text"].strip()
                if len(text) <= 2:          # drop cap or noise
                    if title_parts:
                        break               # something already collected → stop
                    continue                # not yet started → skip
                if last_top is not None and line["top"] - last_top > 40:
                    break                   # gap too large
                title_parts.append(text)
                last_top = line["top"]
            elif title_parts:
                break

        candidate = " ".join(title_parts).strip()
        if len(candidate) >= 10:
            return candidate               # found a plausible title

    return ""


# ── DOCX ───────────────────────────────────────────────────────────────────────

def _check_docx_archive(file_bytes: bytes) -> None:
    """Reject decompression bombs before python-docx inflates anything.

    zipfile never inflates a member beyond its declared size, so checking the
    declared sizes is sufficient.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            members = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        raise DocumentError("failed") from None
    xml_size = sum(m.file_size for m in members
                   if m.filename.lower().endswith((".xml", ".rels")))
    if (len(members) > config.MAX_DOCX_MEMBERS
            or xml_size > config.MAX_DOCX_XML_MB * 1024 * 1024
            or sum(m.file_size for m in members) > config.MAX_DOCX_TOTAL_MB * 1024 * 1024):
        raise DocumentError("too_complex")


def _parse_docx(file_bytes: bytes) -> dict:
    from docx import Document

    _check_docx_archive(file_bytes)
    parts: list[str] = []
    total = 0
    for paragraph in Document(io.BytesIO(file_bytes)).paragraphs:
        text = paragraph.text
        if not text.strip():
            continue
        parts.append(text[:config.MAX_TEXT_CHARS - total])
        total += len(parts[-1]) + 1
        if total >= config.MAX_TEXT_CHARS:
            break
    raw_text = "\n".join(parts)
    return _structured(raw_text, extract_title(raw_text), "Regex")


# ── Main structured entry point ───────────────────────────────────────────────

def parse_document(file_bytes: bytes, kind: str) -> dict:
    """Local (offline) parsing.  Returns title, abstract, keywords, body,
    raw_text and parse_source ('Layout' | 'Regex').
    """
    return _parse_pdf(file_bytes) if kind == "pdf" else _parse_docx(file_bytes)
