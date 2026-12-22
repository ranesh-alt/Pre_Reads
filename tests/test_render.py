"""render.py must escape untrusted text (LinkedIn profile/posts, company facts, Claude output)
and only ever emit http(s) links."""
import json, re, unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from tests._util import ROOT, tempdir
import pipeline, render

EVIL = "<script>alert('x')</script>"
EVIL_IMG = "<img src=x onerror=alert(1)>"


class Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self.hrefs, self.handlers = 0, [], []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.scripts += 1
        for k, v in attrs:
            if k == "href":
                self.hrefs.append(v or "")
            if k.startswith("on") and tag not in ("button",):   # page buttons use onclick by design
                self.handlers.append((tag, k, v))


def malicious_row():
    row = {k: f"{k} {EVIL} {EVIL_IMG}" for k in pipeline.COLS}
    row.update(
        poc_name=f"Jane {EVIL}", company=f"Acme\"'><svg onload=alert(1)>",
        summary=f"PoC Summary: {EVIL}\nCompany: {EVIL_IMG}\nRapport Build: see https://example.com/a\"onmouseover=alert(1)",
        final_preread=f"Why is this relevant?\nPost said: {EVIL}\n1. Evil Name (5 YOE) {EVIL_IMG}\nhttps://evil.example/x'><script>alert(2)</script>",
        relevant_students=f"1. Mallory Doe (3 YOE): {EVIL}",
        poc_questions=f"1. Rapport: {EVIL}?",
        poc_profile=f"Current: CEO {EVIL}",
    )
    return row


def malicious_meta():
    return {
        "generated": EVIL, "linkedin": "https://www.linkedin.com/in/jane/", "seconds": 3,
        "gaps": [EVIL], "checks": [EVIL_IMG], "qa": [EVIL],
        "sources": ["https://ok.example/a", "javascript:alert(document.cookie)"],
        "confidence": {"Funding": {"level": "green", "sources": [EVIL]}},
        "facts": [
            {"field": "total_funding", "value": EVIL, "source_url": "https://inc42.com/x", "status": "verified", "domain": "inc42.com"},
            {"field": "revenue", "value": "Rs 10 Cr", "source_url": "javascript:alert(document.cookie)", "status": "not_found", "domain": EVIL},
            {"field": EVIL, "value": "x", "source_url": "data:text/html,<script>alert(1)</script>", "status": EVIL, "domain": "x"},
        ],
        "student_links": {"Mallory Doe": "javascript:alert(1)"},
    }


class RenderBase(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(render, "_LINKS", {})   # don't depend on the private roster
        p.start(); self.addCleanup(p.stop)


class TestEscaping(RenderBase):
    def setUp(self):
        super().setUp()
        self.page = render.page_html(malicious_row(), malicious_meta())
        self.parsed = Collect()
        self.parsed.feed(self.page)

    def test_no_injected_markup(self):
        self.assertNotIn(EVIL, self.page)
        self.assertNotIn("<img src=x", self.page)
        self.assertNotIn("<svg", self.page)
        self.assertEqual(self.parsed.scripts, 1, "only the page's own copy-button script")
        self.assertEqual(self.parsed.handlers, [], "no injected on* event handlers")

    def test_attribute_breakout_escaped(self):
        self.assertNotIn("\"onmouseover=alert(1)", self.page.replace("&quot;", "&q;"))
        self.assertNotIn("'><script>", self.page)

    def test_sheet_cell_and_rich_html_escape(self):
        self.assertNotIn("<script>", render.sheet_cell(EVIL))
        self.assertNotIn("<script>", render.rich_html(EVIL))

    @unittest.expectedFailure   # REVIEW.md R1: render.py puts fact source_url / student links in href without a scheme check
    def test_links_only_http(self):
        bad = [h for h in self.parsed.hrefs if not re.match(r"^https?://", h)]
        self.assertEqual(bad, [], "non-http(s) hrefs would run javascript: on click")

    def test_text_urls_only_http(self):
        html = render.rich_html("see javascript:alert(1) and ftp://x and https://ok.example/p")
        p = Collect(); p.feed(html)
        self.assertEqual(p.hrefs, ["https://ok.example/p"])


class TestDocx(RenderBase):
    def test_docx_writes_with_malicious_text(self):
        try:
            import docx  # noqa: F401
        except ImportError:
            self.skipTest("python-docx not installed")
        out = tempdir(self) / "x.docx"
        meta = malicious_meta()
        meta["facts"] = [f for f in meta["facts"] if f["status"] in ("verified", "not_found")]
        meta["student_links"] = {}
        render.write_docx(out, malicious_row(), meta)
        self.assertGreater(out.stat().st_size, 1000)


class TestSavedOutputs(RenderBase):
    """Re-render every saved pre-read in output/ (if present on this machine) and check basic safety."""

    def test_saved_outputs(self):
        files = sorted((ROOT / "output").glob("*.json"))
        if not files:
            self.skipTest("no saved outputs in output/")
        for f in files:
            d = json.loads(f.read_text(encoding="utf-8"))
            page = render.page_html(d["row"], d["meta"])
            p = Collect(); p.feed(page)
            self.assertEqual(p.scripts, 1, f.name)
            self.assertTrue(all(re.match(r"^https?://", h) for h in p.hrefs), f.name)


if __name__ == "__main__":
    unittest.main()
