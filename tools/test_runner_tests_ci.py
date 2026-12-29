#!/usr/bin/env python3
"""#2491, #5694: every test_*.py under tools/ must run in CI; fail with the list of those that do not.

A file runs when tools/run_tool_tests.py matches it (its PATTERNS) or a step of tests.yml names it.
SKIP lists a test that is deliberately not run, with the reason.
Run: python3 tools/test_runner_tests_ci.py
"""
import re, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import run_tool_tests as R

SKIP = {"tools/test_garden.py": "the test gardener script, named like a test; it reads GitHub and can open an issue (#5547)",
        "tools/gamefront/test_setup.py": "a hand test on the server: it needs bubblewrap and ends with an error without it (tools/gamefront/README.md)"}


def workflow_text(root=ROOT):
    """tests.yml without its comment lines: a file that only a comment names does not run."""
    f = Path(root) / ".github/workflows/tests.yml"
    return "\n".join(l for l in f.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")) if f.exists() else ""


def missing(root=ROOT, patterns=None, skip=None):
    """The test_*.py files under tools/ that no CI pattern matches, no step of tests.yml names and no skip entry names."""
    patterns = R.PATTERNS if patterns is None else patterns
    skip = SKIP if skip is None else skip
    out = []
    ran = {p.relative_to(root).as_posix() for pat in patterns for p in Path(root).glob(pat)}      # the glob of run_tool_tests.py: `*` stays in its folder
    ran |= set(re.findall(r"python3 (tools/\S+\.py)\b", workflow_text(root)))
    for p in sorted((Path(root) / "tools").rglob("test_*.py")):
        rel = p.relative_to(root).as_posix()
        if rel not in ran and rel not in skip and not {"node_modules", ".runs", "__pycache__"} & set(p.parts):
            out.append(rel)
    return out


def workflow_runs_tools_tests(root=ROOT):
    return re.search(r"run:\s*python3 tools/run_tool_tests\.py\b", workflow_text(root)) is not None


if __name__ == "__main__":
    # the check on the real tree
    bad = missing()
    assert not bad, "tests under tools/ that no CI step or pattern runs: %s" % bad
    assert workflow_runs_tools_tests(), "tests.yml does not run tools/run_tool_tests.py"
    assert all(Path(ROOT / k).exists() for k in SKIP), "SKIP names a file that does not exist"
    assert all(v.strip() for v in SKIP.values()), "every SKIP entry needs a reason"
    # #5694: the two files no workflow ran, by name
    ran = set(R.files()) | set(re.findall(r"python3 (tools/\S+\.py)\b", workflow_text()))
    assert {"tools/ci/test_no_personal_email.py", "tools/herdr/factory-board/test_away_view.py"} <= ran
    assert not set(SKIP) & set(R.files(all_files=True)), "a SKIP entry that does run"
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
        # #5694: a new folder is seen; a step of tests.yml that names the file is enough, a comment is not
        (Path(d) / "tools/new/deep").mkdir(parents=True)
        (Path(d) / "tools/new/deep/test_far.py").write_text("")
        assert missing(d) == ["tools/new/deep/test_far.py"], missing(d)
        (Path(d) / ".github/workflows").mkdir(parents=True)
        wf = Path(d) / ".github/workflows/tests.yml"
        wf.write_text("  # run: python3 tools/new/deep/test_far.py\n")
        assert missing(d) == ["tools/new/deep/test_far.py"], "a comment runs nothing"
        wf.write_text("  run: python3 tools/new/deep/test_far.py\n")
        assert missing(d) == [], missing(d)
    print("test_runner_tests_ci OK")
