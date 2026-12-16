# #2181 the batch skill template's Acceptance line asks for the batch's own Fixes line
# (runner pre-check 4 needs `Fixes #<batch>` in the PR body).
# Run: python3 tools/test_batch_skill.py
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
S = ROOT / ".claude" / "skills" / "batch" / "SKILL.md"
t = S.read_text(encoding="utf-8")
lines = t.splitlines()
i = -1
for n, line in enumerate(lines):
    if line == "## Acceptance":
        i = n
        break
acc = lines[i + 1] if i >= 0 and i + 1 < len(lines) else ""
fails = []
if i < 0:
    fails.append("no '## Acceptance' in the batch template")
if "Fixes #<this batch>" not in acc:
    fails.append("Acceptance line must ask for `Fixes #<this batch>`")
if "Fixes #a, Fixes #b" not in acc:
    fails.append("Acceptance line must still ask for one Fixes line per member")
if fails:
    print("FAIL:")
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("ok")
