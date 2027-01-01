"""Tier 2: find the title from font sizes on the first PDF page."""

from collections import defaultdict
from typing import Optional


def detect_title_by_font(chars: list, page_height: float) -> str:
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
