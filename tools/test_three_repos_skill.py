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
if "he runs them, agents never do" not in t:
    fails.append("the T3/T5 ready-scripts line must stay unchanged (no permission expansion)")
if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok")
