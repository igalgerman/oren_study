# #3365 the three-repos skill matches the paused state: no passed deadline, create-repo and the
# remote switch go through script_gate.py (owner order 4 Dec), privatising stays owner-only.
# Run: python3 tools/test_three_repos_skill.py
import sys
from pathlib import Path
t = (Path(__file__).resolve().parents[1] / ".claude" / "skills" / "three-repos" / "SKILL.md").read_text(encoding="utf-8")
fails = []
if "deadline" in t.lower():
    fails.append("the skill still speaks of a deadline")
if "GO line" not in t or "one time answer" not in t:
    fails.append("must say the move starts on the GO line plus the owner's one time answer")
if "agents never do" in t:
    fails.append("must not say agents never run the create-repo script")
if "script_gate.py" not in t:
    fails.append("create-repo and the remote switch must go through script_gate.py")
if "owner-only" not in t or "private" not in t:
    fails.append("making the old repo private must stay owner-only")
if "owner-merge" not in t and "owner's OK" not in t:
    pass
if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok")
