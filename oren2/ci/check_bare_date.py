#!/usr/bin/env python3
"""#2661: list game test files (oren2/tests/*.js) that read the calendar date with a bare `new Date()` / `Date()` /
`new Date(Date.now()...)` and neither use the fixed clock helper (`fixedClock`, tests/lib.js) nor say `clock-ok:` (a file that
only compares against the same real clock). A date-dependent test goes red on some days (the #685 ask break, every 3rd day).
Plain `Date.now()` (elapsed time, timeouts) is exempt: it does not pick a calendar day; only a date made from it is flagged.
Exit 1 when the list is not empty. python3 oren2/ci/check_bare_date.py"""
import re, sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
BARE = re.compile(r"new Date\(\s*\)|(?<![\w.])Date\(\s*\)|new Date\(\s*Date\.now\(")
OK = re.compile(r"fixedClock|clock-ok:")


def offenders(folder=TESTS):
    out = []
    for p in sorted(Path(folder).glob("*.js")):
        t = p.read_text(encoding="utf-8", errors="replace")
        if BARE.search(t) and not OK.search(t):
            out.append(p)
    return out


if __name__ == "__main__":
    bad = offenders()
    for p in bad:
        print("bare Date() without fixedClock/clock-ok: %s" % p)
    sys.exit(1 if bad else 0)
