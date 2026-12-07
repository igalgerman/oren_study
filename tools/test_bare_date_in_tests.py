#!/usr/bin/env python3
"""#2661: the check that bans a bare Date() in game tests (tools/check_bare_date.py) lists a fixture with a bare Date and
does not list one that uses the fixed clock helper (or a `clock-ok:` marker). python3 tools/test_bare_date_in_tests.py"""
import unittest
from pathlib import Path
import check_bare_date as C

FIX = Path(__file__).resolve().parent / "fixtures" / "clock"


class BareDate(unittest.TestCase):
    def test_bare_date_is_listed(self):
        self.assertEqual([p.name for p in C.offenders(FIX)], ["bare.test.js"])

    def test_helper_and_marker_are_not_listed(self):
        names = [p.name for p in C.offenders(FIX)]
        self.assertNotIn("fixed.test.js", names)
        self.assertNotIn("marked.test.js", names)

    def test_real_game_tests_have_none(self):
        self.assertEqual([p.name for p in C.offenders(C.TESTS)], [])


if __name__ == "__main__":
    unittest.main()
