#!/usr/bin/env python3
"""TEMPLATE for a new owner script (#1486, #1673). Copy it to tools/owner_scripts/<issue>_<name>.py. Never run the template itself.
Who runs a copy (#3972): the agents, through tools/runner/script_gate.py (Opus approver first, #2422), wherever the hard stops allow. It is the
  owner's only when a hard stop keeps it his (registry kind 'owner-only') or the gate refuses it; he then gets ONE ready command, never manual
  steps: python3 tools/owner_run.py --cmd <id> prints it and copies it to his clipboard.
Registry rule (#2547): every new owner script adds ONE entry to tools/owner_scripts/registry.json in the same PR (id, file, status pending, kind
  'agent' or 'owner-only' + a KEEP reason, secret if it asks for a secret, added UTC); 'agent' unless a hard stop applies. CI (tools/test_owner_run.py)
  fails on an unregistered script. Acceptance line for every owner-script issue: "the script has its entry in tools/owner_scripts/registry.json".
Settings rule (#2049): a script that sets a runner setting writes the untracked tools/runner/config.local.toml, never the tracked config.toml.
Rules: backup first (outside the repo, print the path); change nothing if something is unexpected; print the undo.
  --check  = dry run: changes NOTHING (no file, PR, setting, backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
  no flags = the real run.
Run from the repo root: python3 tools/owner_scripts/<name>.py [--check]"""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print (config owner_python), never `python3`

def main(check=False):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    # 1. read-only checks; if something is unexpected: print why, "Nothing changed.", return 1
    if check:
        print("CHECK: would back up X, change Y. Nothing changed."); return 0
    # 2. backup first, print its path; 3. the change; 4. print "Undo: ..."
    print("Done. Undo: " + _py.cmd("tools/owner_scripts/<name>.py --undo"))   # next-step/undo lines always go through _py.cmd (#2431)
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))
