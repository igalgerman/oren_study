#!/usr/bin/env python3
"""#5985: the old page's certificate uses the single dummy name (oren2/kidname.json), on screen and spoken.
A failure names the place only, never the text found. Page gone (#5707) = nothing to check. python3 oren2/ci/test_oldpage_cert.py"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = ROOT / "oren2" / "kidname.json"


def old_pages():
    """The top-level pages with a certificate (only the old page has one); [] once it is gone."""
    pages = [p.read_text(encoding="utf-8") for p in sorted(ROOT.glob("*/index.html"))]
    return [html for html in pages if "showCert" in html or "cert-name" in html]


def bad_places(html, name):
    """The certificate places that do not hold exactly `name`."""
    cert = re.search(r"^function showCert\(\)\{.*?^\}", html, re.S | re.M)
    body = cert.group(0) if cert else ""
    shown = re.findall(r'<div class="cert-name">(.*?)</div>', body, re.S)
    greeting = ", אתה בנאי המספרים"
    spoken = [text.partition(greeting)[:2] for text in re.findall(r"lastInstr='([^']*)'", body)]
    return [place for place, matches in (
        ("name element", shown == [name]),
        ("spoken sentence", spoken == [(name, greeting)]),
    ) if not matches]


class OldPageCert(unittest.TestCase):
    def test_certificate_uses_the_single_name(self):
        name = json.loads(NAMES.read_text(encoding="utf-8"))["tokens"]["KID_NAME"]["dummy"]
        for html in old_pages():
            self.assertFalse(bad_places(html, name), "certificate places without the single name")

    def test_each_place_is_checked_alone(self):
        page = "function showCert(){\n  x=`<div class=\"cert-name\">%s</div>`;\n  lastInstr='%s, אתה בנאי המספרים!';\n}\n"
        self.assertEqual(bad_places(page % ("A", "A"), "A"), [])
        self.assertEqual(bad_places(page % ("A B", "A"), "A"), ["name element"])
        self.assertEqual(bad_places(page % ("A", "A B"), "A"), ["spoken sentence"])
        self.assertEqual(bad_places(page % ("A", "A, B"), "A"), ["spoken sentence"])
        self.assertEqual(bad_places("", "A"), ["name element", "spoken sentence"])


if __name__ == "__main__":
    unittest.main()
