"""Column-aware plain-text extraction from PDF pages."""

import re
from bisect import bisect_left
from typing import Optional


def extract_text_from_pdf(pdf) -> str:
    """Extract text from all pages with two-column layout awareness."""
    parts = []
    for page in pdf.pages:
        text = _extract_page_text_smart(page)
        if text:
            parts.append(text)
    return join_hyphens("\n".join(parts))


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

    # Sorted starts + binary search: O((words + bands) log words)
    starts = sorted(w["x0"] for w in words)
    x = lo
    while x < hi:
        count = bisect_left(starts, x + bw) - bisect_left(starts, x)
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


def join_hyphens(text: str) -> str:
    """Join words split across lines with a trailing hyphen (column-layout artefact).

    "cross-\\nchan" → "cross-chan"  (preserves compound-word hyphen)
    """
    return re.sub(r"(\w)-\n(\w)", r"\1-\2", text)
