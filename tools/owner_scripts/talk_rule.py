#!/usr/bin/env python3
"""Owner script (owner 9 Dec 2026; #1486, #1673). Agents never run it. Adds ONE line, the Talk rule, to the role rules: (1) the JARVES master copy
~/.claude/jarves-flow.md and every JARVES CLAUDE.local.md copy, line at the end of '## JARVES: one manager, the workflow ledger decides'; (2) the kid roles of THIS
repo: CLAUDE.md ('Be proactive', read by every role: inbox, workers, reviewers, observer, governor too), ORCHESTRATOR.md ('Your job, always'),
docs/roles/EXECUTOR.md ('How you work') and docs/roles/INSPECTOR_HANDOFF.template.md ('How to work'). The list is TARGETS (16 files). It edits CLAUDE.md and instruction
files, so it is NEVER auto-run (owner to-do card only). The kid files are tracked: after the run they show as changed in the checkout; commit them through a PR.
Rules: backup of every file first (outside the repo, ~/factory_backups/talk-rule-<time>/, path printed); changes nothing if any file is missing, unreadable or
unexpected (the section is not found exactly once, or the file already has a half copy of the line); a file that already has the line stays as it is (no duplicate);
verifies every file reads back as the old text plus exactly that one line before it says Done; if a check fails all files are restored; prints the undo.
  --check    = dry run: changes NOTHING (no file, no backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below)."""
import argparse, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

CR, LF = chr(13), chr(10)
MARKER = "Talk rule (owner 9 Dec 2026)"
LINE = ("- Talk rule (owner 9 Dec 2026): every role (orchestrator, executor, governor, inspector) stays free to talk; all work "
        "runs in background sub-agents; reply to any message within 2 minutes.")
# #3690: CLAUDE.md, EXECUTOR.md and the inspector template have size caps (tools/runner/startup.py), so the same run also cuts examples, issue numbers and
# parentheticals in those files. No rule clause, no "who decides" and nothing about what reaches the owner is cut; the rule line itself keeps every clause
# (only the example list "(scans, checks, fixes, PR steps)" is gone). A wording that is not there exactly once stays as it is.
TRIMS = {"CLAUDE.md": ((" (no copyrighted characters/brands, even if the kid likes them)", " (no copyrighted characters or brands)"), (" (the old repo igalgerman/a is history only)", ""),
                       (" (test chat, test key)", ""), (" (Simplicity first)", ""), (" (#1092)", ""), (" (#2052)", ""), (" (#903)", ""), (" (#149)", ""), (" (created lazily)", ""), (" (its `HOME`)", "")),
         "INSPECTOR_HANDOFF.template.md": ((" (no CronCreate, no loop, no scheduled task)", ""), (" (herdr name `orchestrator`)", ""), (" (#1213)", ""), (" (#608)", ""), (" (#636)", ""), (" (#783)", ""),
                                           (" (KIND = ASK, ANSWER, TASK, RESULT, ALARM)", ""), (" (#1338)", ""), (" (#2602)", ""), (" (it keeps the long context)", "")),
         "EXECUTOR.md": ((" (urgent = express)", ""), (" (checks, causes, evidence, logs, chat-answer records, drafts, real-run tests)", ""), (" (it has ~1 GB RAM free)", ""), (" (once per session)", ""), (" (labels, comments, closing done issues)", ""),
                         (" (herdr name `orchestrator`)", ""), (" (No Enter key is needed.)", ""), (" (#1128)", ""), (" (#1482)", ""), (" (#3449)", ""))}
JHEAD, JNEXT = "## JARVES: one manager, the workflow ledger decides", "## PRs"
ROOT = Path(__file__).resolve().parents[2]      # the repo checkout this script lives in
# (file, heading of the section that gets the line as its last bullet, the heading right after that section)
TARGETS = [(Path.home() / ".claude" / "jarves-flow.md", JHEAD, JNEXT)] + [(Path("C:/work") / d / "CLAUDE.local.md", JHEAD, JNEXT) for d in (
    "jarves-main", "jarves-rules", "jarves-unlock", "jarvis", "jarvis-wfreview", "wt/plan-336", "wt-cloud-perms",
    "wt-deprecate-legacy", "wt-flake", "wt-gh71", "wt-sqlite")] + [
    (ROOT / "CLAUDE.md", "## Be proactive (every role; owner, 26 Nov 2026)", "## Owner load (owner, 28 Nov 2026; audit `reports/10-owner-load.md`, #906)"),
    (ROOT / "ORCHESTRATOR.md", "## Your job, always", "## Owner questions: ONE place (#193)"),
    (ROOT / "docs" / "roles" / "EXECUTOR.md", "## How you work", "## How you report"),
    (ROOT / "docs" / "roles" / "INSPECTOR_HANDOFF.template.md", "## How to work", "## UPDATE")]

def trim(text, name):
    """Pure: text with the TRIMS wordings of that file name cut once (a wording that is not there exactly once stays)."""
    for old, new in TRIMS.get(name, ()):
        if text.count(old) == 1: text = text.replace(old, new)
    return text

def edit(text, HEAD=JHEAD, NEXT=JNEXT):
    """Pure: text with LINE added as the last bullet of the HEAD section (default: the JARVES one). -> (new_text, 'add'|'have') or (None, reason)."""
    n = text.count(MARKER)
    if n == 1 and text.count("\n" + LINE + "\n") == 1: return text, "have"
    if n: return None, "has the marker but not exactly the expected line"
    if text.count("\n" + HEAD + "\n") != 1 and not text.startswith(HEAD + "\n"): return None, f"section '{HEAD}' not found exactly once"
    i = text.find("\n" + NEXT + "\n")
    if i < 0 or text.count("\n" + NEXT + "\n") != 1: return None, f"'{NEXT}' heading not found exactly once"
    if text.find(HEAD) > i: return None, "section order is unexpected"
    if not text[:i].endswith("\n"): return None, "no blank line before the next section"
    if CR in text[text.find(HEAD):i + 1]: return None, "the section has Windows line endings (unexpected)"
    body = text[:i - 1]            # up to the end of the last bullet (the blank line is text[i-1:i+1])
    if not body.split("\n")[-1].lstrip().startswith("- "): return None, "the section does not end with a bullet"
    return body + "\n" + LINE + text[i - 1:], "add"

def main(check=False, targets=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    targets = [(Path(t[0]), *t[1:]) if isinstance(t, tuple) else (Path(t), JHEAD, JNEXT) for t in (TARGETS if targets is None else targets)]
    plan = []
    for t, head, nxt in targets:
        if not t.is_file(): print(f"{t} is not there. Nothing changed."); return 1
        try: b = t.read_bytes(); s = b.decode("utf-8")
        except (OSError, UnicodeDecodeError) as e: print(f"{t} cannot be read ({e}). Nothing changed."); return 1
        new, how = edit(s, head, nxt)   # other parts of a file may have Windows line endings (kept as they are); the edited section must not
        if new is None: print(f"{t}: {how}. Nothing changed."); return 1
        if how == "add": new = trim(new, t.name)     # #3690: the shortened wording goes in with the line
        plan.append((t, b, new, how))
        print(f"  {t}: {'adds the line' if how == 'add' else 'already has the line'}")
    todo = [p for p in plan if p[3] == "add"]
    if not todo: print("Already done: every file has the Talk rule line. Nothing changed."); return 0
    if check: print(f"CHECK: would back up {len(todo)} file(s), add one line to each and cut examples, issue numbers and parentheticals nearby in CLAUDE.md, EXECUTOR.md and the inspector template (stays within the size caps). Nothing changed."); return 0
    bak = Path(backup_dir or Path.home() / "factory_backups" / f"talk-rule-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True)
    undo = []
    for k, (t, b, _, _) in enumerate(todo):
        (bak / f"{k:02d}_{t.parent.name}_{t.name}").write_bytes(b)
        undo.append(f"copy {bak / f'{k:02d}_{t.parent.name}_{t.name}'} over {t}")
    print(f"Backup: {bak}")
    done = []
    try:
        for t, b, new, _ in todo:
            done.append((t, b)); t.write_bytes(new.encode("utf-8"))
            got = t.read_bytes().decode("utf-8")
            exp = trim(b.decode("utf-8"), t.name); nl = LF
            if got != new or got.count(MARKER) != 1 or len(got.split(LF)) != len(exp.split(LF)) + 1 or got.replace(nl + LINE, "", 1) != exp:
                raise ValueError(f"{t} does not read back as the old text plus one line")
    except (OSError, ValueError) as e:
        bad = []
        for t, b in done:
            try: t.write_bytes(b)
            except OSError: bad.append(t)
        if bad: print(f"Stopped half-way ({e}). Not restored: {', '.join(map(str, bad))}. Undo:\n  " + "\n  ".join(undo)); return 2
        print(f"Stopped ({e}); all files are restored. Nothing changed."); return 1
    print(f"Done. Added the Talk rule line to {len(todo)} file(s) and cut examples, issue numbers and parentheticals nearby in CLAUDE.md, EXECUTOR.md and the inspector template (no rule clause). Undo (copy the backups back):\n  " + "\n  ".join(undo))
    print("Check again: " + _py.cmd("tools/owner_scripts/talk_rule.py --check"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check))
