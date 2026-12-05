"""Regression tests for the security findings.  No network access."""

import contextlib
import io
import time
import unittest
import zipfile
from unittest import mock

import requests

from src import config, security
from src.document_parser import DocumentError, _parse_tei, sniff_kind
from src.parse_service import parse_upload
from src.report import _segment_html, to_dataframe
from src.search_service import TIMEOUT_MESSAGE, run_search, sanitize_candidate
from src.searchers import springer_searcher
from src.searchers.http import SearchError
from src.similarity import Scorer
from src.sources import SourceConfig

_EVIL = {
    "title": '=HYPERLINK("http://evil.example","x")', "url": "javascript:alert(1)",
    "source": "x", "year": "2020<script>", "authors": "![t](http://evil.example/p.png)",
    "abstract": "<img src=x onerror=alert(1)> federated learning privacy gradient aggregation.",
}


def _docx(paragraphs=("A Study of Federated Learning Privacy", "Abstract", "Body text. " * 30)):
    from docx import Document
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


class OutputEncodingTest(unittest.TestCase):
    def test_candidate_is_sanitised(self):
        c = sanitize_candidate(_EVIL)
        self.assertEqual(c["url"], "")
        self.assertIsNone(c["year"])
        self.assertNotIn("<img", c["abstract"])

    def test_comparisons_survive_markup_stripping(self):
        self.assertEqual(security.clean_text("if a < b and c > d <jats:p>ok</jats:p>", 100),
                         "if a < b and c > d ok")

    def test_html_is_escaped(self):
        scorer = Scorer("<iframe srcdoc=x> federated learning privacy gradient aggregation text.", [])
        result = scorer.score(sanitize_candidate(_EVIL))
        html = "".join(_segment_html(s, "en") for s in result.fingerprint.matched_segments)
        self.assertTrue(html)
        self.assertNotIn("<iframe", html)

    def test_markdown_and_urls(self):
        self.assertNotIn("![", security.escape_markdown(_EVIL["authors"]))
        for bad in ("javascript:alert(1)", "data:text/html,x", "//evil", "http://a b", "file:///c:/x"):
            self.assertEqual(security.safe_url(bad), "", bad)
        self.assertNotIn(")", security.safe_url("https://doi.org/10.1/(x)"))

    def test_csv_formula_injection(self):
        scorer = Scorer("federated learning", [])
        df = to_dataframe([scorer.score(sanitize_candidate(_EVIL))], "en")
        self.assertTrue(df["Title"][0].startswith("'="))

    def test_api_key_never_leaks(self):
        def fake(url, params=None, **kwargs):
            raise requests.ConnectionError(f"failed: {url}?api_key={params['api_key']}")
        with mock.patch("requests.get", fake), self.assertRaises(SearchError) as ctx:
            list(springer_searcher.search("q", 4, api_key="SECRETKEY123"))
        self.assertNotIn("SECRETKEY123", str(ctx.exception))


class UploadTest(unittest.TestCase):
    def test_xml_entity_expansion_rejected(self):
        xml = ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "AAAA">]>'
               '<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc><titleStmt>'
               '<title>&a;</title></titleStmt></fileDesc></teiHeader></TEI>')
        self.assertIsNone(_parse_tei(xml))

    def test_type_and_size_checks(self):
        for data, name in ((b"MZ...", "a.pdf"), (b"%PDF-1.4", "a.exe"), (b"x", "a.docx")):
            with self.assertRaises(DocumentError):
                sniff_kind(data, name)
        with self.assertRaises(DocumentError) as ctx:
            sniff_kind(b"%PDF-" + b"0" * (config.MAX_UPLOAD_MB << 20), "a.pdf")
        self.assertEqual(ctx.exception.code, "too_large")

    def test_zip_bomb_rejected_quickly(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", b"A" * ((config.MAX_DOCX_XML_MB + 5) << 20))
        start = time.monotonic()
        with self.assertRaises(DocumentError) as ctx:
            parse_upload(out.getvalue(), "bomb.docx")
        self.assertEqual(ctx.exception.code, "too_complex")
        self.assertLess(time.monotonic() - start, 15)

    def test_document_not_uploaded_unless_opted_in(self):
        with mock.patch("requests.post") as post:
            parsed = parse_upload(_docx(), "paper.docx")
            with self.assertRaises(DocumentError):
                parse_upload(b"%PDF-1.4 broken", "paper.pdf")
        post.assert_not_called()
        self.assertEqual(parsed["parse_source"], "Regex")
        self.assertIn("Federated", parsed["title"])

    def test_hung_parser_is_killed(self):
        with mock.patch.object(config, "PARSE_TIMEOUT", 0.01), self.assertRaises(DocumentError) as ctx:
            parse_upload(_docx(), "paper.docx")
        self.assertEqual(ctx.exception.code, "timeout")


class DependencyTest(unittest.TestCase):
    def test_every_search_dependency_imports(self):
        import bs4, lxml, scholarly  # noqa: F401


class SearchServiceTest(unittest.TestCase):
    @staticmethod
    def _source(sid, delay=0.0, fail=False):
        def search(query, max_results=5):
            time.sleep(delay)
            if fail:
                raise SearchError("HTTP 500")
            yield {"title": f"paper {sid}", "url": "https://x/y", "source": sid,
                   "year": 2020, "authors": "", "abstract": "privacy gradient model"}
            yield {"title": "shared paper", "url": "", "source": sid,
                   "year": None, "authors": "", "abstract": "privacy"}
        return SourceConfig(id=sid, display_name=sid, search=search, slider_range=(1, 5, 5))

    def test_concurrent_dedup_errors_and_deadline(self):
        sources = [self._source("a", 0.5), self._source("b", 0.5),
                   self._source("c", fail=True), self._source("d", delay=30)]
        start = time.monotonic()
        report = run_search(sources, "q", {s.id: 5 for s in sources}, {},
                            "privacy gradient model", [], deadline=1.5)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(sorted(r.title for r in report.results),
                         ["paper a", "paper b", "shared paper"])
        self.assertEqual(report.errors, {"c": "HTTP 500", "d": TIMEOUT_MESSAGE})


if __name__ == "__main__":
    unittest.main()
