# #1595 the play-review skill exists and states the private report location and the privacy rule.
# Run: python3 tools/test_play_review_skill.py
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
S = ROOT / ".claude" / "skills" / "play-review" / "SKILL.md"
fails = []
def need(ok, msg):
    if not ok: fails.append(msg)

need(S.is_file(), "missing .claude/skills/play-review/SKILL.md")
t = S.read_text(encoding="utf-8") if S.is_file() else ""
fm = re.match(r"---\nname: play-review\ndescription: .+\n---\n", t)
need(bool(fm), "front matter needs name: play-review and a description")
need("Play data never goes to GitHub" in t, "privacy rule marker missing")
need("HOME" in t and "playlog" in t, "private report location (playlog HOME folder) not stated")
need("tools/playlog.py" in t, "must reuse tools/playlog.py")
for k in ["sessions and flow", "went well", "went badly", "repetition", "new features", "bugs", "ranked improvements",
          "last review", "Log quality", "duplicate check", "Acceptance", "short summary"]:
    need(k.lower() in t.lower(), f"section/term missing: {k}")
need("tools/file.py" in t, "issues must be filed through tools/file.py")
need("--state all" in t, "duplicate check must cover open and closed")
# #5793: the skill names the real CLAUDE.md section, an English summary and a key-word duplicate search
need("CLAUDE.md 'Play data never goes to GitHub'" in t and "Privacy rules" not in t, "must name the CLAUDE.md section 'Play data never goes to GitHub'")
need("short summary** in plain English" in t and "plain Hebrew" not in t, "the owner summary is in plain English")
need('--search "<key word>"' in t, "duplicate check must also search by key word")
if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok")
