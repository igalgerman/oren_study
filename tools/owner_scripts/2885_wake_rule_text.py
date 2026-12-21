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
Wake an agent only if it must act or answer now.
| Type of message | What happens |
|---|---|
| A question for the owner, or something only the owner can do | wake the inspector (`NEEDS OWNER:` / `NEEDS YOU:`; a message that asks the owner to do something is always sent as a question, even if worded as news) |
| Answer or result of something the owner or an agent asked | wake the one who asked |
| An order | wake the receiver |
| An alarm only the receiver can fix | wake them once, no copies (one owner per alarm) |
| Restart mechanics (a failed refresh too) | keep |
| News and progress | no wake: read it when needed (`python3 tools/runner/startup.py state`, the run records) |
| Repeated reminders and copies of alarms | send once, drop, or group into the 3-hour digest |
Dot requests stay pushed. The first usage alarm of the day stays; later ones go into the digest. Workers and remote launches send no exit note (`hc run --no-notify`; the runner tracks exits). Code: `tools/runner/test_wake_rule_2885.py`.

"""
FLOW_ANCHOR = "## The runner does the rest\n"
FLOW_OLD1 = "- Executor and orchestrator send the inspector at most 3 lines, each starting `NEEDS OWNER:` / `NEEDS YOU:` / `FYI:`, plus the path of the full report file (never the report itself)."
FLOW_NEW1 = ("- Executor and orchestrator wake the inspector only with a line that starts `NEEDS OWNER:` / `NEEDS YOU:` (something only the owner can do), or an answer to what the inspector asked, "
             "plus the path of the full report file (never the report itself). No `FYI:` lines, no progress or status news: it is read from `startup.py state` and the run records (#2885). "
             "The orchestrator never re-sends Dot text the bridge already delivered.")
FLOW_OLD2 = "FACTORY NO, ROY REQUEST UNANSWERED, DOT NO ACK, refused posts,"
FLOW_NEW2 = "FACTORY NO, refused posts,"
FLOW_OLD3 = "any NEEDS OWNER line.\n"
FLOW_NEW3 = "any NEEDS OWNER line. DOT NO ACK, DOT NO ROY ACK, ROY REQUEST UNANSWERED, DOT MESSAGE UNANSWERED and DOT LINK NOT DELIVERED go into the 3-hour digest (#2885).\n"
ORCH_OLD = "straight to the executor and gives you a one-line FYI to the orchestrator."
ORCH_NEW = "straight to the executor and sends you no FYI unless it needs an action from you (#1513, #2885)."
EXEC_OLD = "directly, with a one-line FYI to the orchestrator;"
EXEC_NEW = "directly, with no FYI to the orchestrator unless it needs an action from it (#1513, #2885);"
# #3343 put the same rule (no FYI, link to FLOW.md 'Task and report rule') into ORCHESTRATOR.md and EXECUTOR.md: that wording counts as done.
RULE_3343 = "FLOW.md, **Task and report rule**"
# #3357 reworded the same FLOW.md line (NEEDS lines only, status via journal_events.py note): that wording counts as done too.
RULE_3357 = "(an answer is NEEDS YOU); status/FYI: `journal_events.py note"
FLOW_3357 = "status/FYI: `journal_events.py note <source> <text>` (#3357)"
# (file, old, new[, other text that says it is already done])
EDITS = (("FLOW.md", FLOW_OLD1, FLOW_NEW1, FLOW_3357), ("FLOW.md", FLOW_OLD2, FLOW_NEW2), ("FLOW.md", FLOW_OLD3, FLOW_NEW3),
         ("FLOW.md", FLOW_ANCHOR, WAKE_SECTION + FLOW_ANCHOR), ("ORCHESTRATOR.md", ORCH_OLD, ORCH_NEW, RULE_3343, RULE_3357),
         ("docs/roles/EXECUTOR.md", EXEC_OLD, EXEC_NEW, RULE_3343, RULE_3357))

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
        if new in cur or any(d in cur for d in done): continue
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

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
