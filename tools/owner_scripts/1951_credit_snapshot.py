#!/usr/bin/env python3
"""Owner script (#1951, #1486, #1673). Agents never run it. Sets the credit balance snapshot in ~/.oren/credit_budget.json:
balance_snapshot_usd = <usd> (the money LEFT on the Console billing page, NOT 'most recent credit', which is the last grant amount)
and snapshot_time = now (UTC). The board and the stale-snapshot alarm (credit_watch.snapshot_tick) read these two fields.
Rules: backup first (~/.oren/backups/1951-<time>/, path printed); changes nothing if the file is missing, is not a JSON object,
or the number is not a positive amount; prints the undo.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1951_credit_snapshot.py 87.50 --check   (then without --check)"""
import argparse, json, os, shutil, sys, time
from pathlib import Path

def budget_path():
    p = os.environ.get("OREN_CREDIT_BUDGET_FILE")
    return Path(p) if p else Path.home() / ".oren" / "credit_budget.json"

def main(usd, check=False, path=None, backup_dir=None, now=None):
    """-> 0 done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    path = Path(path or budget_path())
    dry_no_usd = usd is None and check   # --check without an amount: still a dry run, shows the file and the two fields
    if not dry_no_usd and not (usd is not None and 0 < usd < 100000): print(f"{usd} is not a balance in USD. Nothing changed."); return 1
    try: f = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError: print(f"{path} not found. Nothing changed."); return 1
    except (OSError, ValueError) as e: print(f"{path} cannot be read as JSON ({e}). Nothing changed."); return 1
    if not isinstance(f, dict): print(f"{path} is not a JSON object. Nothing changed."); return 1
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now if now is not None else time.time()))
    print(f"File: {path}\n  balance_snapshot_usd: {f.get('balance_snapshot_usd')} -> {'<usd>' if dry_no_usd else format(usd, '.2f')}\n  snapshot_time: {f.get('snapshot_time')} -> {stamp}")
    if check: print("CHECK: would back up the file and write these two values. Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups" / f"1951-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True); shutil.copy2(path, bak / path.name); print(f"Backup: {bak / path.name}")
    undo = f"Undo: copy {bak / path.name} over {path}"
    try:
        f["balance_snapshot_usd"], f["snapshot_time"] = round(usd, 2), stamp
        tmp = path.with_name(path.name + ".tmp1951"); tmp.write_text(json.dumps(f, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"); os.replace(tmp, path)
    except OSError as e: print(f"Write failed ({e}). {undo}"); return 2
    print(f"Done. {undo}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("usd", type=float, nargs="?", help="the money left on the Console billing page, in USD (e.g. 87.50)")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:])
    if a.usd is None and not a.check: print("usage: 1951_credit_snapshot.py <usd> [--check]  (the amount is required without --check)"); sys.exit(2)
    sys.exit(main(a.usd, check=a.check))
