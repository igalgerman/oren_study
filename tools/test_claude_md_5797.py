"""#5797: the small prompt-audit fixes in CLAUDE.md hold. Run: python3 tools/test_claude_md_5797.py"""
import re
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
text = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
# 1. the duplicate check keeps the recent-200 list AND searches older issues by key word, one word at a time
assert "--state all --limit 200" in text
assert 'For older ones add `--search "<key word>"`, one word at a time.' in text
# 2-4. unsure = leave it out; no ETA formula in prose (eta.py computes it); sub-agents only for parts worth their start-up reading
assert "When unsure whether something is needed, leave it out." in text and "ask, or leave it out" not in text
assert "ETA = now +" not in text and "python3 tools/runner/eta.py" in text
assert "split independent parts to sub-agents when each is big enough to repay its start-up reading" in text
# 5. every `python3 <file>.py` command names a file that exists at the repo root; question cards are Hebrew
missing = [p for p in re.findall(r"python3 ([\w./-]+\.py)", text) if not (REPO / p).is_file()
           and not (p.startswith("oren2/") and not (REPO / "oren2").is_dir())]   # CI also runs without the game tree (rm -rf oren2); game-tree-ok
assert not missing, f"commands name files that do not exist: {missing}"
assert "python3 oren2/build_talents.py" in text   # game-tree-ok: wording only
assert "Talk to the user in English (question cards are in Hebrew)." in text
# 6. size cap
assert len(text) <= 10500, len(text)   # the room the pending owner script 3290 needs: tools/test_owner_scripts_caps_3537.py
print("ok #5797 CLAUDE.md")
