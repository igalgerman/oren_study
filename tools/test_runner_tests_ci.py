#!/usr/bin/env python3
"""#2491: every tools/runner/test_*.py must run in the tools CI job; fail with the list of those that do not.

The tools job runs `python3 tools/run_tool_tests.py`, which runs the files its PATTERNS match.
SKIP lists a runner test that is deliberately not run, with the reason (empty: nothing is disabled).
Run: python3 tools/test_runner_tests_ci.py
"""
import fnmatch, glob, os, re, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import run_tool_tests as R

SKIP = {}  # {"tools/runner/test_x.py": "reason"}; empty on purpose


def missing(root=ROOT, patterns=None, skip=None):
    """The tools/runner/test_*.py files under root that no CI pattern matches and no skip entry names."""
    patterns = R.PATTERNS if patterns is None else patterns
    skip = SKIP if skip is None else skip
    out = []
    for p in sorted(glob.glob(str(Path(root) / "tools/runner/test_*.py"))):
        rel = Path(p).relative_to(root).as_posix()
        if rel in skip:
            continue
        if not any(fnmatch.fnmatch(rel, pat) for pat in patterns):
            out.append(rel)
    return out


def workflow_runs_tools_tests(root=ROOT):
    wf = (Path(root) / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    return re.search(r"run:\s*python3 tools/run_tool_tests\.py\b", wf) is not None


if __name__ == "__main__":
    # the check on the real tree
    bad = missing()
    assert not bad, "runner tests that the tools CI job does not run: %s" % bad
    assert workflow_runs_tools_tests(), "tests.yml does not run tools/run_tool_tests.py"
    assert all(Path(ROOT / k).exists() for k in SKIP), "SKIP names a file that does not exist"
    assert all(v.strip() for v in SKIP.values()), "every SKIP entry needs a reason"
    # a fake extra test that no pattern matches makes the check fail with its name
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "tools/runner").mkdir(parents=True)
        (Path(d) / "tools/runner/test_ok.py").write_text("")
        assert missing(d) == [], missing(d)
        assert missing(d, patterns=["tools/test_*.py"]) == ["tools/runner/test_ok.py"]
        assert missing(d, patterns=["tools/test_*.py"], skip={"tools/runner/test_ok.py": "why"}) == []
        # a pattern list that lost the runner glob names every runner test
        (Path(d) / "tools/runner/test_fake_extra.py").write_text("")
        got = missing(d, patterns=["tools/split/test_*.py"])
        assert "tools/runner/test_fake_extra.py" in got, got
    print("test_runner_tests_ci OK")
