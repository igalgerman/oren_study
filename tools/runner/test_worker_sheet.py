"""#4788 step 5: lean worker start-up. Workers read the one-page worker sheet, not CLAUDE.md (already loaded) and FLOW.md whole.
Run: python3 tools/runner/test_worker_sheet.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-sheet-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
from pathlib import Path
import runner as r

SHEET = Path(__file__).resolve().parents[2] / "docs" / "agents" / "worker-sheet.md"
text = SHEET.read_text(encoding="utf-8")
assert len(text) <= 4000, f"the worker sheet is one page: {len(text)} chars, cap 4000"
for must in ("view.py issue", "Acceptance", "grep -n", "build_talents.py", "{{KID_NAME}}", "name_guard.py", "only the runner merges", "RESULT: DONE", "QUESTION:", "file.py issue",
             "permission card", "fresh output folder", "never delete files to clean up", "Read tool"):      # #6034
    assert must in text, must
prompts = {"cloud": r.remote_worker_prompt(1, "pack"), "cloud tools": r.remote_worker_prompt(1, "pack", tools=True), "local": r.worker_prompt(1, "pack"),
           "cloud resolve": r.remote_resolve_prompt(1, ["a.js"], "lane/1")}
for name, p in prompts.items():
    assert "worker-sheet.md" in p, name
    assert "Read CLAUDE.md and FLOW.md" not in p and "read CLAUDE.md and FLOW.md" not in p, name
for name in ("cloud", "cloud tools", "local"):
    assert "never read them whole" in prompts[name], name + ": the hot-file hint"
print("test_worker_sheet ok")
