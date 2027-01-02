"""#4343 one place for the switches of the task-hygiene parts (Build 1). No model, no owner config file.
state(name) -> a string from env HYGIENE_<NAME> (upper case, - as _), else .runs/hygiene_flags.json (a value by name, then a running rule trial, rule_trial.py), else the default of FLAGS.
on(name) is True unless the state is "off"; log_only(name) is True when the state is "log". A fix flag set to "off" restores today's behaviour."""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rundir

FLAGS = {   # name -> default state
    # sorted-list: start (#5281: one entry per line, sorted; tools/runner/test_list_files.py)
    "alarm-text": "on",
    "auto-batch": "on",   # #4917 (owner, #4788): every 10 min a batch for 2-5 ready small P2/P3 issues of one area + sub, together about 150 lines at most (batch_plan.auto, #6814): on | off (off = manual /batch only)
    "batch": "on",   # 1B: one flag per creator fix, "off" = today's behaviour
    "board-rules": "off",   # #4486 Build 3b: the board upkeep rules 9, 20, 27, 28, 32, 33, 34 (board_rules.py; their proposals take the groomer's two keys): off | log | on (lands off; the groomer's own mode still decides shadow or apply)
    "bug-reports": "on",
    "canary": "on",   # 1B: one flag per creator fix, "off" = today's behaviour
    "diagnosis": "on",
    "done-lines": "off",   # 2D: the two definition-of-done prompt lines (Build 4): off | on | split (odd issue numbers only)
    "flag-holds": "off",   # 2C: the 30 minute hold of a flagged ordinary task; goes on with the groomer (Build 3), never before
    "groom": "off",   # 3A-3D (#4345, #4520): the ONE switch of the AI cleaner, its reviewer, the event triggers and the owner's classes: off | shadow | on (lands off: nothing runs, no GitHub write; shadow = proposals and reviews, nothing applied on his tasks either)
    "guess-files": "log",   # #5068 (g4): the groomer adds ONE `Files (groomer-guessed): a, b` line to a blocked task or a blocker that names no file (guess_files.py; the script first, the proposer for the rest; two keys, undo): off | log | on (log: the would-be lines go to .runs/guess_files_would.json, nothing is written on GitHub)
    "health": "on",
    "intake-cap": "log",   # 1D: off | log | on (starts at log: counts, blocks nothing)
    "intake-rules": "log",   # #4485 stage 1: rules 10 and 21, no tiny tasks, the card and a priority at filing (tools/file.py): off | log | on (log: nothing refused or written, the would-be is printed)
    "learning": "off",   # 4C (#4347): loop cases, cause lines, lessons file, retro section, creator columns: off | on
    "loop-gate": "shadow",   # #4324: the re-spend gate (proof for red, no second review, stop after a pass, the 4-run ladder, the Acceptance quality gate): off | shadow | on
    "main-red": "on",
    "marking": "on",   # 2B: the owner's own / careful / hands-off / ordinary marking; "off" = every flag counts as on an owner's task: nothing is applied
    "measured": "on",   # #4916 (owner, 4788): an agent's new non-game issue needs a `Measured:` line (a number or a #/PR/run ref), else tools/file.py refuses it: on | off (off = filed as before)
    "owner-rules": "on",   # #4347: the owner decisions of 16 Dec (rule 31: 2 Sonnet failures -> Opus; rule 11: 3 failed attempts -> stop and decide): on | off
    "owner-summary": "on",   # 1E: off | on
    "polish": "on",   # 1B: one flag per creator fix, "off" = today's behaviour
    "prestart-rules": "log",   # #4485 stage 2: the light check, rule 30 and the card refresh at a pick: off | log | on (log: only the would-be goes to .runs/prestart_rules_log.jsonl)
    "repair": "off",   # 4A/4B (#4347): REPAIR of a task text + the text repair split test: off | shadow | split (odd issue numbers only, until the gate decides) | on
    "severity-levels": "off",   # 2D: the review severity hook lines S1-S5 (Build 4): off | shadow | on
    "skeptic": "off",   # 2A (#4344): the skeptic call at intake: off | on (lands dark; the orchestrator switches it on, step 1 of design section 10)
    "split-blocked": "off",   # #5068 (g): the groomer splits a blocked task whose files differ from the blocker's (split_blocked.py; proposals take the groomer's two keys): off | on (lands off; the groomer's own mode still decides shadow or apply)
    "start-gate": "log",   # 2C: the clock holds + the pick check: off | log | on (log: nothing is held or closed, the would-be is logged)
    "still-true": "on",   # 1B shared check
    "tester-hold": "on",   # #6245: no tester session on a Cloudflare preview from 27 Dec 2026 02:00 (tester.hold); ends by itself with PR 6173: on | off (off = testers start as before)
    "unblock-priority": "on",   # #5068 (i) (owner, 21 Dec): a task that blocks others is ordered by the most urgent task it blocks (unblock_priority.py; computed, no label is changed): on | off
    "value-gate": "on",           # #5716 (owner, 24 Dec): a factory task an agent opens shows its value, else parked on a list or dropped (value_gate.py, tools/file.py): off | on
    # sorted-list: end
}

def _runs():
    return rundir.runs()

ACTS = "rule_acts.jsonl"     # #5907: one line each time a rule that leaves no other trace acted (rule_trial.py counts them)

def acted(name, now=None, runs=None, key=None):
    """Never raises. A test (OREN_TEST) that names no folder writes nothing. `key` = the case (a task, a day): a rule asked again and again about one case counts once."""
    try:
        if runs is None and os.environ.get("OREN_TEST"): return
        p = Path(runs or _runs()) / ACTS; p.parent.mkdir(parents=True, exist_ok=True)
        row = {"rule": name, **({} if key is None else {"key": str(key)})}
        tail = json.dumps(row)[1:]
        if key is not None and p.exists() and tail in p.read_text(encoding="utf-8"): return
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": time.time() if now is None else now, **row}) + "\n")
    except Exception: pass

def state(name, path=None, now=None):
    """#5907: a running rule trial (`_trial` {rule, until} in the file, rule_trial.py) reads "off" until it expires; a value set by name wins."""
    if name not in FLAGS: raise KeyError(f"unknown hygiene flag {name!r}")
    v = os.environ.get("HYGIENE_" + name.upper().replace("-", "_"))
    if v: return v.strip().lower()
    try:
        d = json.loads((Path(path) if path else _runs() / "hygiene_flags.json").read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get(name), str): return d[name].strip().lower()
        t = d.get("_trial") if isinstance(d, dict) else None
        if isinstance(t, dict) and t.get("rule") == name and (time.time() if now is None else now) < float(t.get("until") or 0): return "off"
    except (OSError, ValueError, TypeError): pass
    return FLAGS[name]

def on(name, path=None): return state(name, path) != "off"
def log_only(name, path=None): return state(name, path) == "log"
