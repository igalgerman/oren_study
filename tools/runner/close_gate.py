#!/usr/bin/env python3
"""#5385: run the closing gate (runner.finish_issue: live check, `LIVE:` line, close) by hand for a game issue whose PR was merged outside a runner run.
No model run.  python3 tools/runner/close_gate.py <issue number>
Exit 0 = closed; 1 = refused or the gate kept it open (the line says why); 2 = bad arguments."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

def refusal(n, R):
    """'' when issue n may go to the closing gate (a merged PR, no open PR, a game issue), else why not."""
    try:
        opened = R.remote.open_prs(n, run=R.run)
        if opened: return f"it has an open PR ({', '.join('#%s' % p['number'] for p in opened)})"
        if not R.remote.pr_where(n, run=R.run, state="merged")[0]: return "it has no merged PR"
    except R.remote.ReadRefused as e: return f"its PRs cannot be read ({e})"
    if not R.merged_is_game(n): return "it is not a game issue: post its own `LIVE: <what was read, date>` line and close it"
    return ""

def close(n, R=None, say=print):
    if R is None: import runner as R
    why = refusal(n, R)
    if why: say(f"#{n}: refused, {why}"); return 1
    if R.finish_issue(n, f"Closing gate run by hand (close_gate.py, #5385).{R.merged_proof(n)}", live=R.live_proof_retry()):
        say(f"#{n}: closed"); return 0
    say(f"#{n}: not closed by the gate (no LIVE proof, a failed check, a missing CAUSES line or main-red): see the issue's comments and {R.RUNS / 'runner.log'}")
    return 1

def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) != 1 or not a[0].lstrip("#").isdigit(): print(__doc__); return 2
    return close(int(a[0].lstrip("#")))

if __name__ == "__main__": sys.exit(main())
