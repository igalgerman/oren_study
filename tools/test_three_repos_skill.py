# #3365 the three-repos skill matches the paused state: no passed deadline, the move starts on the
# GO line plus the owner's one time answer. Nothing else changed (no permission change).
# Run: python3 tools/test_three_repos_skill.py
import sys
from pathlib import Path
t = (Path(__file__).resolve().parents[1] / ".claude" / "skills" / "three-repos" / "SKILL.md").read_text(encoding="utf-8")
fails = []
if "deadline" in t.lower():
    fails.append("the skill still speaks of a deadline")
if "GO line" not in t or "one time answer" not in t:
    fails.append("must say the move starts on the GO line plus the owner's one time answer")
# #3644: create-repo and the remote switch run via script_gate.py (owner order 4 Dec); privatise stays owner-only.
if "he runs them, agents never do" in t:
    fails.append("the old 'agents never do' line must be replaced (#3644)")
if "script_gate.py" not in t or "privatise" not in t or "owner-only" not in t:
    fails.append("must say create-repo and remote switch go through script_gate.py and privatise stays owner-only")
if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok")
