#!/usr/bin/env python3
"""#3600: docs/rule-enforcement.md (which rules code can enforce) stays honest: every row has Code? and Prose filled in, every `yes` row names at least
one check file in backticks, every named file exists, CLAUDE.md and every role doc have
rows, and every row whose prose is `removed` also names a check marked `(new)`.
The game-tree files (oren2/) are skipped when that tree is absent (the infra-only CI job). The self-test breaks a copy of the list each way.
Run: python3 tools/test_rule_enforcement_list.py"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "rule-enforcement.md"
SOURCES = ("CLAUDE.md", "FLOW.md", "ORCHESTRATOR.md", "EXECUTOR.md", "INSPECTOR_HANDOFF.template.md", "executor_queue.md", "state.template.md",
           "worker-sheet.md", "flow-tester", "flow-inspector", "flow-upkeep")   # CLAUDE.md and every agent role doc: each needs its own rows
PATH = re.compile(r"`((?:tools|oren2|\.github|docs|\.claude)/[\w./-]+?\.(?:py|js|sh|yml|md|json))`")

def problems(text, root=ROOT):
    out, rows = [], [l for l in text.splitlines() if l.startswith("| ") and not l.startswith("| Source") and not l.startswith("|---")]
    if len(rows) < 25: out.append(f"only {len(rows)} rule rows (CLAUDE.md and the role docs need a row per rule)")
    for s in SOURCES:
        if not any(l.startswith(f"| {s} ") or l.startswith(f"| {s} |") for l in rows): out.append(f"no rule row for {s}")
    for l in rows:
        c = [x.strip() for x in l.strip().strip("|").split("|")]
        if len(c) != 5: out.append(f"not 5 columns: {l[:60]}"); continue
        src, rule, code, check, prose = c
        if not code.lower().startswith(("yes", "no", "partly")): out.append(f"Code? is not yes/no/partly: {rule[:50]}")
        if not prose.startswith(("keep", "removed")): out.append(f"Prose is not keep/removed: {rule[:50]}")
        paths = PATH.findall(check)
        if code.lower().startswith("yes") and not paths: out.append(f"yes with no check file: {rule[:50]}")
        if prose.startswith("removed") and "(new)" not in check: out.append(f"prose removed but the check is not a new #3600 check: {rule[:50]}")
        for p in paths:
            if p.startswith("oren2/") and not (root / "oren2").is_dir(): continue   # game-tree-ok: skipped when the game tree is absent
            if not (root / p).exists(): out.append(f"missing check file {p} ({rule[:40]})")
    return out

if __name__ == "__main__":
    text = DOC.read_text(encoding="utf-8")
    bad = problems(text)
    assert not bad, "docs/rule-enforcement.md:\n" + "\n".join(bad)
    # self-test: each kind of rot is caught
    first = next(l for l in text.splitlines() if l.startswith("| CLAUDE.md Layout | game voice"))
    assert problems(text.replace(first, first.replace("oren2/ci/test_game_voice.py", "tools/test_nothing.py")))
    assert problems(text.replace(first, first.replace("`oren2/ci/test_game_voice.py` (new)", "")))
    assert problems(text.replace(first, first.replace("| yes |", "| maybe |")))
    assert problems(text.replace(first, first.replace("| removed |", "| gone |")))
    other = next(l for l in text.splitlines() if "no hard-coded repo names" in l)
    assert problems(text.replace(other, other.replace("(new)", "")) ) == [] and problems(text.replace(other, other.replace("| keep |", "| removed |")))
    assert problems("\n".join(text.splitlines()[:12]))
    assert any("no rule row for INSPECTOR" in p for p in problems("\n".join(l for l in text.splitlines() if not l.startswith("| INSPECTOR"))))
    print("ok #3600 rule-enforcement list is consistent")
