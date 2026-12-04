#!/usr/bin/env python3
"""#1826: the daily retro loop. Every RETRO recommendation gets an answer line; the next retro opens with one SYMPTOM line per symptom.
Static + pure, no network, no play data. Run: python3 tools/runner/test_retro_answers.py"""
import os
os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import retro_answers as RA

def body(n):
    return "Nightly retro\n\n" + "\n".join(f"RETRO: fix thing {i} | EVIDENCE: #{300 + i}" for i in range(1, n + 1)) + "\nHANDOFF-INSPECTOR:\nx"

# 7 recommendations, 5 answers (comments, inline) -> fails with the 2 missing ones
comments = ["ANSWER 1: #501", "ANSWER 2: declined: duplicate of #12", "ANSWER 3: #502", "thanks, noted", "ANSWER 4: #503"]
inline = body(7).replace("RETRO: fix thing 5 | EVIDENCE: #305", "RETRO: fix thing 5 | EVIDENCE: #305 | ANSWER: #504")
missing = RA.unanswered(inline, comments)
assert [r["n"] for r in missing] == [6, 7], missing
assert RA.unanswered(inline, comments + ["ANSWER 6: #1", "ANSWER 7: declined: not now"]) == []
assert [r["n"] for r in RA.unanswered(body(2), ["ANSWER 1: "])] == [1, 2], "an empty answer is no answer"
assert [r["n"] for r in RA.unanswered(body(2), ["ANSWER 9: #1"])] == [1, 2], "an answer for a number that does not exist counts for nothing"
rc = RA.main_text(inline, comments)
assert rc[0] == 1 and "6" in rc[1] and "7" in rc[1], rc
assert RA.main_text(body(1), ["ANSWER 1: #5"])[0] == 0
print("ok answers: 7 recommendations, 5 answers -> the 2 missing ones")

# symptoms: counts only
assert RA.symptom_line("merge waits", 4, 0) == "SYMPTOM: merge waits | NOW: gone | COUNT: 4 -> 0"
assert RA.symptom_line("label gaps", 3, 2) == "SYMPTOM: label gaps | NOW: still there | COUNT: 3 -> 2"
assert RA.symptom_line("x", 0, 0).startswith("SYMPTOM: x | NOW: gone")
assert RA.parse_symptoms("SYMPTOM: a | NOW: gone | COUNT: 1 -> 0\nRETRO: b | EVIDENCE: #1") == ["a"]
assert RA.symptoms_missing(["a", "b"], "SYMPTOM: a | NOW: gone | COUNT: 1 -> 0") == ["b"]
assert RA.symptoms_missing(["a"], "SYMPTOM: a | NOW: still there | COUNT: 2 -> 2") == []
print("ok symptom lines")

# the docs say the rule
ct = (ROOT / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
for must in ("SYMPTOM:", "gone", "still there", "retro_answers.py"):
    assert must in ct, f"cloud-tasks.md lacks: {must}"
orch = (ROOT / "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert "retro_answers.py" in orch and "declined: reason" in orch, "ORCHESTRATOR.md must state the answer rule"
print("ok docs")
