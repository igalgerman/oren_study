"""#5904: does a PR quietly test less? Pure, no model. Input: the REST file list of the PR (`repos/<repo>/pulls/<n>/files`: filename, status, patch,
previous_filename). Finds a deleted test file, a net loss of checks in a test, and a new skip (also a quarantine line or a game suite taken off the list).
A move or rename is no removal, and a skip inside a brand-new test is none. Called by precheck.weak_fails."""
import re
from collections import Counter

TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*\.test\.(?:m?js|sh))$|(^|/)tests/.*\.(?:py|m?js|sh)$")
CHECK = re.compile(r"\bassert(?:[A-Z_]\w*)?\b|\b(?:ok|check|chk|eq|expect)\(|\bpytest\.raises\b")   # the check words of this repo's python and game tests
SKIP = re.compile(r"(?:^|[;:{)]\s*)(?:(?:test|it|describe)\.skip(?:If)?\b|x(?:it|describe|test)\(|@(?:unittest\.)?skip|@?pytest\.(?:mark\.)?(?:skip(?:if)?|xfail)\b|raise (?:unittest\.)?SkipTest\b|self\.skipTest\()"   # at a statement's start, not inside a string
                  r"|\bskip.*\b(?:sys\.exit|process\.exit)\(0?\)\s*;?\s*\}?\s*(?:#.*|//.*)?$", re.I)
QUARANTINE = re.compile(r"(^|/)tests/quarantine\.txt$")
RUN_SH = "tests/run.sh"
MOVED_SHARE = 0.7       # a removed test whose lines show up (this share or more) in the added lines of other tests was moved, not deleted

def _diff(patch, sign): return [l[1:].strip() for l in (patch or "").split("\n") if l.startswith(sign) and l[1:].strip()]
def _code(lines): return [l for l in lines if not l.startswith(("#", "//", "*"))]
def _count(pattern, lines): return sum(len(pattern.findall(l)) for l in _code(lines))
def _suites(lines): return {a or b for l in lines if l.startswith("SUITES=(") for a, b in re.findall(r'"([^"]+)"|([\w.-]+)(?=[\s)])', l[len("SUITES=("):])}

def relevant(path):
    """Pure: can a change of `path` make the PR test less? (the diff is fetched only then)."""
    return bool(TEST_FILE.search(path) or QUARANTINE.search(path) or path.endswith(RUN_SH))

def findings(files):
    """Pure: the file list -> one plain line per finding ([] = the PR tests no less)."""
    out, tests = [], []
    for f in files or []:
        name, prev = f.get("filename") or "", f.get("previous_filename") or ""
        if QUARANTINE.search(name):
            if _code(_diff(f.get("patch"), "+")): out.append(f"new skip: a suite added to {name}")
        elif TEST_FILE.search(name) or TEST_FILE.search(prev):
            if prev and not TEST_FILE.search(name): out.append(f"deleted test file: {prev} (renamed to {name}, which is no test)")
            else: tests.append((name, f.get("status"), _diff(f.get("patch"), "-"), _diff(f.get("patch"), "+")))
        if name.endswith(RUN_SH):
            gone = _suites(_diff(f.get("patch"), "-")) - _suites(_diff(f.get("patch"), "+"))
            if gone: out.append(f"new skip: suite(s) taken off the list in {name}: {', '.join(sorted(gone))}")
    tests_in = list(tests)
    added = Counter(l for _, _, _, plus in tests for l in plus)
    for name, status, minus, plus in tests:
        if status == "removed" and not (minus and sum((Counter(minus) & added).values()) >= MOVED_SHARE * len(minus)):
            out.append(f"deleted test file: {name}")
            tests = [t for t in tests if t[0] != name]
    removed = Counter(l for _, _, minus, _ in tests for l in minus)
    moved = removed & added                     # the same line removed somewhere and added somewhere: moved, counts on neither side
    left_minus, left_plus = Counter(moved), Counter(moved)
    rows = []
    for name, status, minus, plus in tests:
        m, p = Counter(minus), Counter(plus)
        dm, dp = m & left_minus, p & left_plus; left_minus -= dm; left_plus -= dp
        rows.append((name, status, list((m - dm).elements()), list((p - dp).elements()), minus, plus))
    for name, status, minus, plus, all_minus, all_plus in rows:
        if status != "removed":
            lost = _count(CHECK, minus) - _count(CHECK, plus)
            if lost > 0: out.append(f"{lost} fewer check(s) in {name}")
        if status == "added" and not any(s == "removed" for _, s, _, _ in tests_in): continue      # a brand-new test cannot test less than main did
        if _count(SKIP, all_plus) > _count(SKIP, all_minus): out.append(f"new skip in {name}")
    return out
