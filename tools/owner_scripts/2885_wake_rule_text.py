#!/usr/bin/env python3
"""Owner script (#2885, #1486, #1673): puts the wake rule ('wake an agent only if it must act or answer now') into the role and instruction files:
FLOW.md (Inspector noise; new section 'When to wake an agent'), ORCHESTRATOR.md and docs/roles/EXECUTOR.md (no FYI to the orchestrator for a task the inspector sends
the executor: this removes the conflict with the inspector handoff and its start prompt, which already say no FYI, #1513). Agents never run it.
Rules: already there -> nothing touched; backup first (outside the repo, paths printed); change nothing if the old text is not found exactly; undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and says what it would change.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/2885_wake_rule_text.py [--check]"""
import argparse, os, shutil, sys, time
from pathlib import Path

WAKE_SECTION = """## When to wake an agent (#2885, owner 8 Dec 2026)
Wake an agent only if it must act or answer now: something only the owner can do -> the inspector (`NEEDS OWNER:` / `NEEDS YOU:`, even if worded as news); an answer -> the one who asked; an order -> the receiver; an alarm -> its one owner, once. News, progress and repeated reminders or copies of alarms: no wake (read `startup.py state`, or the 3-hour digest). Dot requests stay pushed; the first usage alarm of the day stays. Restart notes: no wake, but a failed refresh wakes. Workers and remote launches send no exit note (`hc run --no-notify`).

"""
FLOW_ANCHOR = "## The runner does the rest\n"
FLOW_OLD1 = "- Executor and orchestrator send the inspector at most 3 lines, each starting `NEEDS OWNER:` / `NEEDS YOU:` / `FYI:`, plus the path of the full report file (never the report itself)."
FLOW_NEW1 = ("- Executor and orchestrator wake the inspector only with a `NEEDS OWNER:` / `NEEDS YOU:` line or an answer to what it asked, plus the path of the full report file (never the report itself). "
             "No `FYI:` lines or progress news (#2885); the orchestrator never re-sends Dot text the bridge delivered.")
FLOW_OLD2 = "FACTORY NO, ROY REQUEST UNANSWERED, DOT NO ACK, refused posts,"
FLOW_NEW2 = "FACTORY NO, refused posts,"
FLOW_OLD3 = "any NEEDS OWNER line.\n"
FLOW_NEW3 = "any NEEDS OWNER line. DOT NO ACK, DOT NO ROY ACK, ROY REQUEST UNANSWERED, DOT MESSAGE UNANSWERED, DOT LINK NOT DELIVERED: 3-hour digest (#2885).\n"
ORCH_OLD = "straight to the executor and gives you a one-line FYI to the orchestrator."
ORCH_NEW = "straight to the executor and sends you no FYI unless it needs an action from you (#1513, #2885)."
EXEC_OLD = "directly, with a one-line FYI to the orchestrator;"
EXEC_NEW = "directly, with no FYI to the orchestrator unless it needs an action from it (#1513, #2885);"
# #3343 put the same rule (no FYI, link to FLOW.md 'Task and report rule') into ORCHESTRATOR.md and EXECUTOR.md: that wording counts as done.
RULE_3343 = "FLOW.md, **Task and report rule**"
# #3537: FLOW.md has a size cap (tools/runner/startup.py): the same change shortens nearby wording (no rule changes), so the file never grows. Each is a normal edit below.
FLOW_TRIMS = ((" State: `upkeep_*` keys in `nightly.state.json`. Test: `tools/runner/test_backlog_upkeep.py`.", ""),
              (" The nightly line `ALARMS` prints per rule opened/acted on.", ""),
              (" (new state file without a fixture, `no_window` lint, infra/game split, utf8run, projects, watchdog guard)", ""),
              (" A new state file needs a fixture and a case there, or the test fails with its name (#2304).", ""),
              (" Test: `tools/runner/test_ask_ledger.py`.", ""),
              ("; the exact rule is in `docs/agents/owner-only-areas.md`", ""),
              (" Off: revert this.", ""),
              ("Every detail (merge variants, head moved, agent approval #1607, watchdog backstops, in-flight reload): ", "Details: "),
              (" (a repeated ask is `REPEAT`, keeps its first date and is listed first)", " (a repeated ask is `REPEAT`)"),
              ("Reading the card, regression layers, revert rules: [flow-health]", "Details: [flow-health]"),
              (" (the owner only sees `ready-for-human` / `needs-triage`)", ""),
              (" Test: `tools/runner/test_backlog_upkeep.py`.", ""),
              (" (a fix once passed its tests but never fired live, #558)", ""),
              (" (an ADD TASK that names the owner, a priority, an approval or a decision is filed AND still reaches the inspector, guard in `dot_exec.py`)", " (one that names the owner, a priority, an approval or a decision is filed AND reaches the inspector)"))
TRIM_OLDS = {o for o, _ in FLOW_TRIMS}
# (file, old, new[, other text that says it is already done])
EDITS = (*(("FLOW.md", o, n) for o, n in FLOW_TRIMS), ("FLOW.md", FLOW_OLD1, FLOW_NEW1), ("FLOW.md", FLOW_OLD2, FLOW_NEW2), ("FLOW.md", FLOW_OLD3, FLOW_NEW3),
         ("FLOW.md", FLOW_ANCHOR, WAKE_SECTION + FLOW_ANCHOR), ("ORCHESTRATOR.md", ORCH_OLD, ORCH_NEW, RULE_3343),
         ("docs/roles/EXECUTOR.md", EXEC_OLD, EXEC_NEW, RULE_3343))

def _home():
    """The private folder of tools/playlog.py (its HOME; outside the repo): the backups go there."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("playlog_home", Path(__file__).resolve().parents[1] / "playlog.py")
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return Path(m.HOME)

def main(check=False, root=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2]); texts, todo = {}, []
    for name, old, new, *done in EDITS:
        f = root / name
        if name not in texts:
            try: texts[name] = f.read_text(encoding="utf-8")
            except OSError: print(f"{f} not found. Nothing changed."); return 1
        cur = texts[name]
        if (old not in cur if old in TRIM_OLDS else new in cur) or any(d in cur for d in done): continue    # a shortening is done when its old wording is gone
        if cur.count(old) != 1: print(f"{name}: the old wording ({old[:40]!r}...) was not found exactly once. Nothing changed."); return 1
        texts[name] = cur.replace(old, new); todo.append(name)
    if not todo: print("Already done. Nothing changed."); return 0
    files = sorted(set(todo))
    if check:
        for n in files: print(f"CHECK: would back up {n} outside the repo and put the #2885 wake rule wording into it.")
        print("Nothing changed."); return 0
    stamp = time.strftime("%Y%m%d-%H%M%S"); bdir = _home() / "backups"; baks = []
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        for n in files:
            f = root / n; bak = bdir / f"{f.name}.{stamp}"; shutil.copy2(f, bak); baks.append((bak, f)); print(f"Backup: {bak}")
        for n in files: (root / n).write_text(texts[n], encoding="utf-8", newline="\n")
    except OSError as e:
        print(f"Stopped half-way ({type(e).__name__}). Undo: " + "; ".join(f"copy {b} back to {f}" for b, f in baks)); return 2
    print("Done. Undo: " + "; ".join(f"copy {b} back to {f}" for b, f in baks)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))
