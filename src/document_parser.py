"""PDF / DOCX text extraction with three-tier structured parsing.

Parsing priority for PDF:
  1. GROBID API  — ML-based, handles all academic formats   (parsing/grobid.py)
  2. Font-size layout analysis — pdfplumber char data       (parsing/layout.py)
  3. Regex heuristics — fallback, also used for DOCX        (text_processor.py)
"""

import io
from functools import cached_property
from pathlib import Path
from typing import Optional

from src.parsing.grobid import parse_with_grobid
from src.parsing.layout import detect_title_by_font
from src.parsing.pdf_text import extract_text_from_pdf, join_hyphens
from src.text_processor import (
    extract_abstract, extract_body, extract_keywords, extract_title,
)


def _import_pdfplumber():
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber is required: pip install pdfplumber")
    return pdfplumber


class _Pdf:
    """A PDF whose (expensive) column-aware text is extracted at most once,
    however many parsing tiers ask for it."""

    def __init__(self, file_bytes: bytes):
        self.file_bytes = file_bytes

    def open(self):
        return _import_pdfplumber().open(io.BytesIO(self.file_bytes))

    @cached_property
    def column_text(self) -> str:
        with self.open() as pdf:
            return extract_text_from_pdf(pdf)

    def plain_text(self) -> str:
        try:
            return join_hyphens(self.column_text)
        except ImportError:
            raise
        except Exception:
            # Last resort: basic extraction without column handling
            with self.open() as pdf:
                return "\n".join(p.extract_text() or "" for p in pdf.pages)


def _fields_from_text(raw_text: str, title: str) -> dict:
    return {
        "title":    title,
        "abstract": extract_abstract(raw_text),
        "keywords": extract_keywords(raw_text),
        "body":     extract_body(raw_text),
        "raw_text": raw_text,
    }


def _layout_parse(pdf: _Pdf) -> Optional[dict]:
    """Title from font size, the remaining fields from column-aware text."""
    try:
        with pdf.open() as doc:
            if not doc.pages:
                return None
            chars = doc.pages[0].chars
            if not chars:
                return None
            title = detect_title_by_font(chars, doc.pages[0].height)
        if not title or not pdf.column_text.strip():
            return None
        return _fields_from_text(pdf.column_text, title)
    except Exception:
        return None


def parse_pdf(file_bytes: bytes) -> str:
    return _Pdf(file_bytes).plain_text()


def parse_docx(file_bytes: bytes) -> str:
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx is required: pip install python-docx")

    doc = Document(io.BytesIO(file_bytes))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def parse_uploaded_file(uploaded_file) -> str:
    """Backward-compatible: return plain text from uploaded file."""
    file_bytes = uploaded_file.read()
    name = uploaded_file.name.lower()
    if name.endswith(".pdf"):
        return parse_pdf(file_bytes)
    elif name.endswith((".docx", ".doc")):
        return parse_docx(file_bytes)
    else:
        raise ValueError(f"Unsupported file type: {Path(name).suffix}")


def parse_paper(file_bytes: bytes, filename: str) -> dict:
    """Return a structured dict with keys: title, abstract, keywords, body,
    raw_text, parse_source.

    parse_source values: 'GROBID' | 'Layout' | 'Regex'
    """
    if filename.lower().endswith(".pdf"):
        result = parse_with_grobid(file_bytes)
        if result:
            return {**result, "parse_source": "GROBID"}

        pdf = _Pdf(file_bytes)
        result = _layout_parse(pdf)
        if result:
            return {**result, "parse_source": "Layout"}
        raw_text = pdf.plain_text()
    else:
        raw_text = parse_docx(file_bytes)

    # Regex fallback (also the only path for DOCX)
    return {
        **_fields_from_text(raw_text, extract_title(raw_text)),
        "parse_source": "Regex",
    }


def parse_paper_structured(uploaded_file) -> dict:
    """parse_paper() for a file-like object such as a Streamlit upload."""
    file_bytes = uploaded_file.read()
    uploaded_file.seek(0)
    return parse_paper(file_bytes, getattr(uploaded_file, "name", ""))
