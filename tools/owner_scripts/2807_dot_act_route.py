#!/usr/bin/env python3
"""Owner script (#2807): wire (or unwire) the Dot's production route POST /api/dot/act: pause_today and resume_today ONLY, on the family save, no one-time code. Agents never run it.
The switch is the plain Pages variable DOT_ACT_ON (no secret). Set = the route exists (the Dot's own key DOT_READ_KEY opens it, nothing else); unset = the route is gone (403 at the door).
It needs the Dot key to exist already (tools/owner_scripts/2091_dot_read_key.py); it never creates, shows or changes a key or the MCP_TOKEN, and prints no secret.
  no flag   = WIRE: back up the variable names, set DOT_ACT_ON=1, redeploy. Undo = --undo.
  --undo    = delete DOT_ACT_ON and redeploy: the live route is removed (deleting the Dot key does the same).
  --check   = dry run: only reads the Pages project (variable NAMES), changes NOTHING and prints what it would do.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run from the repo root: python3 tools/owner_scripts/2807_dot_act_route.py [--check | --undo]
Live proof after wiring (no child or play data): ask the Dot once for pause_today, then once for resume_today; each answer is {ok, id, state}. See docs/agents/dot-protocol.md ('production entry')."""
import argparse, importlib.util, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
K = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(K)     # the same Cloudflare helpers (token, http, names_of, redeploy) as the dot-key script

NAME = "DOT_ACT_ON"
KEY = "DOT_READ_KEY"
ME = "tools/owner_scripts/2807_dot_act_route.py"

def backup(home, have):
    """Variable NAMES before the change, outside the repo. -> the path."""
    bk = Path(home or K.HOME) / "backups" / "2807_dot_act_route" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "variable_names_before": sorted(have)}), encoding="utf-8")
    return bk

def main(check=False, undo=False, call=None, dispatch=None, home=None, tok=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: K.http(m, K.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    st, d = cf("GET", "")
    have = K.names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % K.PROJECT); return 1
    on = NAME in have
    if undo and not on: out("The route is not wired (%s is not set). Nothing changed." % NAME); return 0
    if not undo and on: out("The route is already wired (%s is set). Nothing changed." % NAME); return 0
    if not undo and KEY not in have:
        out("The Dot key %s does not exist yet, so there is nothing to wire. Run tools/owner_scripts/2091_dot_read_key.py first. Nothing changed." % KEY); return 1
    if check:
        out("CHECK: would %s and redeploy production. Nothing changed." % ("delete %s (the live route is removed)" % NAME if undo else "set %s=1 (the live route POST /api/dot/act: pause_today and resume_today only)" % NAME)); return 0
    out("Backup (variable names): %s" % backup(home, have))
    st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: None if undo else {"type": "plain_text", "value": "1"}}}}})
    if st != 200: out("Could not change %s (HTTP %s). Nothing changed." % (NAME, st)); return 1
    if not K.redeploy(dispatch or K.dispatch_deploy, None, wait, tries, out):
        out("The variable is changed but the redeploy did not finish. Undo: " + _py.cmd(ME + ("" if undo else " --undo")) + " or deploy by hand (step above)."); return 2
    out("Done: the Dot route is %s after the deployment is live. Undo: %s" % ("REMOVED" if undo else "WIRED", _py.cmd(ME + ("" if undo else " --undo"))))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="delete DOT_ACT_ON and redeploy (the live route is removed); without it the script wires the route")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
