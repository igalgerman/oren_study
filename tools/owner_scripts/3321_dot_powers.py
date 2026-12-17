#!/usr/bin/env python3
"""Owner script (#3321, #3716, #1486, #1673): turns the Dot DO switch ON. Agents never run it.
The switch is one small file in the private folder: <private folder>/dot/relay_owner_order = {"on": true, "daily_cap": 3} (the folder is OREN_HOME, else ~/.oren/).
While it is on, a verified Dot request `DO <task> "<your own words>"` starts an owner worker (tools/runner/dot_do.py). It never lets the Dot approve, merge, change settings,
touch money or secrets (hard-stop list), it needs your own quoted message, at most daily_cap workers a day, and every worker's PR still needs the normal review and merge rules.
#3354: the same script also turns the Dot ANSWERER on: <private folder>/dot/answerer = {"on": true} and <private folder>/dot/answerer_profile.json (the tool permissions of ONE read-only Sonnet
run that answers a free-text Dot question: it may read files, git, issues and logs and send ONE answer with slack_io.py answer; no writes, labels, other sends, merges or secrets).
The runner checks the profile again on every start and refuses a widened one. --check shows both switches, --undo turns both off (the answerer's profile file is removed).
Rules: backup of the files first (outside the repo, in the private folder, path printed); changes nothing if the file is unexpected (does not parse, not exactly on + daily_cap);
verifies the switch reads back before it says Done; prints no secret (only on/off and the cap); prints the undo.
  no flag  = turn BOTH ON (the DO daily cap you already set stays, else 3; the answerer gets its profile).
  --undo   = turn BOTH OFF (the DO file stays with on = false; the answerer switch is off and its profile file is removed).
  --check  = dry run: changes NOTHING (no file, no folder, no backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/3321_dot_powers.py [--check | --undo]"""
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

ME = "tools/owner_scripts/3321_dot_powers.py"
DEFAULT_CAP = 3
# #3354 the profile of the answerer run: reads and the ONE answer command only. A copy of dot_answerer.TOOLS (a test checks they are equal; the runner refuses any other profile).
PROFILE = {"tools": ["Read", "Grep", "Glob", "Bash(python3 tools/runner/view.py:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(git status:*)", "Bash(gh issue view:*)",
                     "Bash(gh issue list:*)", "Bash(gh pr view:*)", "Bash(gh pr list:*)", "Bash(python3 tools/runner/slack_io.py answer:*)"], "model": "sonnet", "timeout_s": 600}

def home(): return Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def read(p):
    """-> (on, cap, raw text or None) of the switch file; raises ValueError when it is not exactly {"on": bool, "daily_cap": int >= 0} (daily_cap may be missing)."""
    if not p.exists(): return False, DEFAULT_CAP, None
    raw = p.read_text(encoding="utf-8")
    d = json.loads(raw)
    cap = d.get("daily_cap", DEFAULT_CAP) if isinstance(d, dict) else None
    if not isinstance(d, dict) or set(d) - {"on", "daily_cap"} or not isinstance(d.get("on"), bool) or type(cap) is not int or cap < 0:
        raise ValueError('not {"on": true|false, "daily_cap": N}')
    return d["on"], cap, raw

def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp"); tmp.write_text(json.dumps(d), encoding="utf-8", newline="\n"); os.replace(tmp, p)

def read_ans(p):
    """-> (on, raw text or None) of the answerer switch; raises ValueError when it is not exactly {"on": bool}."""
    if not p.exists(): return False, None
    raw = p.read_text(encoding="utf-8"); d = json.loads(raw)
    if not isinstance(d, dict) or set(d) != {"on"} or not isinstance(d["on"], bool): raise ValueError('not {"on": true|false}')
    return d["on"], raw

def read_profile(p):
    """-> (profile dict or None when there is no file, raw text or None); raises ValueError when the file is not exactly the three profile keys."""
    if not p.exists(): return None, None
    raw = p.read_text(encoding="utf-8"); d = json.loads(raw)
    if not isinstance(d, dict) or set(d) != set(PROFILE): raise ValueError("not a profile of tools, model, timeout_s")
    return d, raw

def main(check=False, undo=False, home=None, backup_dir=None, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    h = Path(home) if home else globals()["home"](); p = h / "dot" / "relay_owner_order"; pa = h / "dot" / "answerer"; pp = h / "dot" / "answerer_profile.json"
    want = not undo
    try: on, cap, raw = read(p); aon, araw = read_ans(pa); prof, praw = read_profile(pp)
    except (OSError, ValueError) as e:     # a folder in its place, unreadable, not json, wrong shape: touch nothing
        out(f"A switch file in {h / 'dot'} is not what this script expects ({e}). Nothing changed."); return 1
    out(f"Dot DO switch: {'ON' if on else 'OFF'} (daily cap {cap}); wanted: {'ON' if want else 'OFF'}")
    out(f"Dot answerer switch: {'ON' if aon else 'OFF'}, profile {'installed' if prof is not None else 'missing'}; wanted: {'ON' if want else 'OFF'}")
    do_done = on == want and (raw is not None or undo)
    ans_done = (aon and prof == PROFILE) if want else (not aon and prof is None)
    if do_done and ans_done:
        out(f"Already {'on' if want else 'off'}. Nothing changed."); return 0
    if check:
        out(f"CHECK: would back up the switch files, then set the DO switch {'ON' if want else 'OFF'} (daily cap {cap}) and the answerer {'ON with its read-only profile' if want else 'OFF (profile removed)'}. Nothing changed."); return 0
    bak = Path(backup_dir) if backup_dir else h / "backups" / "3321_dot_powers" / time.strftime("%Y%m%d-%H%M%S")
    bak.mkdir(parents=True, exist_ok=True)
    olds = [(p, raw, "relay_owner_order"), (pa, araw, "answerer"), (pp, praw, "answerer_profile.json")]
    for _, r, name in olds:
        if r is not None: (bak / name).write_text(r, encoding="utf-8", newline="\n")
    out(f"Backup: {bak}" + ("" if any(r is not None for _, r, _ in olds) else " (there were no switch files)"))
    undo_line = f"Undo: {_py.cmd(ME + ('' if undo else ' --undo'))}"
    try:
        if not do_done: write(p, {"on": want, "daily_cap": cap})
        if want:
            if not ans_done: write(pa, {"on": True}); write(pp, PROFILE)
        else:
            if aon or araw is not None: write(pa, {"on": False})
            if praw is not None: pp.unlink()
        if read(p)[:2] != (want, cap): raise ValueError("the switch does not read back as asked")
        a2, _ = read_ans(pa); pr2, _ = read_profile(pp)
        if (a2, pr2) != ((True, PROFILE) if want else (False, None)): raise ValueError("the answerer files do not read back as asked")
    except (OSError, ValueError) as e:
        try:
            for f, r, _ in olds:
                if r is not None: f.write_text(r, encoding="utf-8", newline="\n")
                else: f.unlink(missing_ok=True)
        except OSError: out(f"Stopped half-way ({e}). To restore: copy the files in {bak} over the ones in {h / 'dot'} (delete the ones that have no backup)"); return 2
        out(f"Stopped ({e}); the old switches are restored. Nothing changed."); return 1
    out(f"Done: the Dot DO switch is {'ON' if want else 'OFF'} (daily cap {cap}), the Dot answerer is {'ON' if want else 'OFF'}. {undo_line}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="turn the switch OFF again; without it the script turns it ON")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
