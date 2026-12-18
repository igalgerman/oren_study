"""#3489 (#3375, #3377, #3380): the switched-off factory code is gone and nothing names it any more. Rollback = revert the PR.
Run: python3 tools/runner/test_3489_removed.py"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
bad = []

def read(p): return Path(p).read_text(encoding="utf-8")

# modules (and their tests) that were removed
for m in ("cloudwatch", "overlap", "health_revert", "ai_governor", "api_credit"):
    for f in (HERE / f"{m}.py", HERE / f"test_{m}.py"):
        if f.exists(): bad.append(f"{f.relative_to(ROOT)} still exists")

# nothing imports or names them (code, config, docs); this test file itself is the only place that spells the names
SELF = Path(__file__).resolve()
names = re.compile(r"\b(cloudwatch|cloud_watch|cloud-watch|cloud_ran|health_revert|ai_governor|ai_governor_refresh_tick|burn_b0_dt_squared|governor_no_reading_lanes|"
                   r"handoff_overlap\w*|api_credit_tick|unused_alert|import overlap|overlap\.tick|overlap\.enabled|WAIT_PROMPT|note_pending|as_name|ai_ready_list|ai_ready\.json|api_credit\.ask|\[api_credit\]|auto-revert|AI overlay|AI governor)\b")
files = [p for p in (list(HERE.glob("*.py")) + list(HERE.glob("*.toml")) + list((ROOT / "docs" / "agents").rglob("*.md")) + [ROOT / "FLOW.md", ROOT / "HOWTO.md"]) if p.exists() and p.resolve() != SELF]
for p in files:
    for i, line in enumerate(read(p).splitlines(), 1):
        mt = names.search(line)
        if mt: bad.append(f"{p.relative_to(ROOT)}:{i} names {mt.group(0)}")

# the pieces that must keep working
sys.path.insert(0, str(HERE))
import os, tempfile
os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-test-")); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import credit_pace      # the credit pace stays

# #4557: recover.py has no passive start or -next name
import recover
import inspect
if "passive" in inspect.signature(recover.control_argv).parameters or "passive" in inspect.signature(recover.rc_name).parameters: bad.append("recover passive argument is back")
if "as_name" in inspect.signature(recover.start_control).parameters: bad.append("recover as_name argument is back")

if bad:
    print("FAIL: " + "\n".join(bad[:60])); sys.exit(1)
print("ok #3489 removed code")
