"""#5904: does a PR quietly test less? Pure, no model. Input: the REST file list of the PR (`repos/<repo>/pulls/<n>/files`: filename, status, patch,
previous_filename). Finds a deleted test file, a net loss of checks after accounting for moves between related tests, and a new skip (also a quarantine line or a game suite taken off the list).
A move or rename is no removal, and a skip inside a brand-new test is none. Called by precheck.weak_fails."""
import re
from collections import Counter

TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*\.test\.(?:m?js|sh))$"
                       r"|(^|/)tests/.*\.(?:py|m?js|sh)$"
                       r"|^tools/runner/scenarios_5523/.*\.py$")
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

def _test_topic(path):
    """Use the test's subject, or the issue number shared by a scenario suite and its helpers."""
    if path.startswith("tools/runner/scenarios_5523/"):
        return "5523"
    stem = path.rsplit("/", 1)[-1].split(".", 1)[0].lower()
    return re.sub(r"^\d+_|_\d+$", "", stem.removeprefix("test_"))


def _related(source, deleted_checks, destination):
    topic = _test_topic(destination)
    if not topic:
        return False
    # Keep issue-number matching in paths. Comments and issue references in
    # assertions are not evidence that a check was moved to a new issue suite.
    source_name = source.rsplit("/", 1)[-1].split(".", 1)[0].lower()
    if re.search(rf"(?:^|_){re.escape(topic)}(?:_|$)", source_name):
        return True
    return not topic.isdecimal() and any(
        re.search(rf"\b{re.escape(topic)}\b", re.split(r"\s(?:#|//)\s", line, maxsplit=1)[0], re.I)
        for line in deleted_checks
    )


def _check_losses(tests):
    # Cancel exact moves first, including across differently named files.
    removed = {name: Counter(line for line in _code(minus) if CHECK.search(line))
               for name, _, minus, _ in tests}
    added = {name: Counter(line for line in _code(plus) if CHECK.search(line))
             for name, _, _, plus in tests}
    for name in removed:
        same = removed[name] & added[name]
        removed[name] -= same
        added[name] -= same
    for checks in removed.values():
        for additions in added.values():
            moved = checks & additions
            checks -= moved
            additions -= moved

    balance = {name: _count(CHECK, added[name].elements()) - _count(CHECK, checks.elements())
               for name, checks in removed.items()}
    credits = {name: count for name, count in balance.items() if count > 0}
    for name, count in balance.items():
        lost = -count
        if lost <= 0:
            continue
        for dest, available in credits.items():
            if available and _related(name, removed[name], dest):
                offset = min(lost, available)
                lost -= offset
                credits[dest] -= offset
                if not lost:
                    break
        if lost:
            yield f"{lost} fewer check(s) in {name}"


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
    added = Counter(line for _, _, _, plus in tests for line in plus)
    has_deleted_file = any(status == "removed" for _, status, _, _ in tests)
    surviving_tests = []
    for name, status, minus, plus in tests:
        if status == "removed":
            shared = sum((Counter(minus) & added).values())
            if not minus or shared < MOVED_SHARE * len(minus):
                out.append(f"deleted test file: {name}")
                continue
        surviving_tests.append((name, status, minus, plus))
        # A skip in a standalone new test does not reduce coverage.
        if (status != "added" or has_deleted_file) and _count(SKIP, plus) > _count(SKIP, minus):
            out.append(f"new skip in {name}")
    out.extend(_check_losses(surviving_tests))
    return out
