"""#5719: the heads the runner's own scripts pushed, so a review PASS is kept when only a script changed the head (no model).
Why: the keep-the-PASS rule (mechsync.only_main_moved) knows clean main merges only. A wording or CI-rule fix by script, and a main merge the script had to solve
(budget.txt, list files), looked like a change of a model and were reviewed again.
Record: RUNS/script_heads.jsonl, one row per push of a script: {"ts", "old", "new", "how": "main" | "fix", "all"} (all = the script did EVERY point of the FIX it ran for).
Only the runner writes it, right after its own push (runner.update_lane, runner.narrow_script); a commit message proves nothing, a head with no row is a model change.
Read by review_cut (the review PASS) and runner_resume (the PASS comment of an older head). A PR that still needs an approver's APPROVE (approver-first, owner label) and
the owner's yes never read it; an ordinary PR whose PASS is kept starts no Opus approver, as after a review of its own (merge.skip_model_run).
CLI: `python3 tools/runner/script_heads.py count [--hours 48] [--runs DIR]`: reviews of a head that only scripts made from a PASSed head (unknown flags: exit 2).
Tests: test_keep_pass.py (end to end), test_review_cut.py, test_head_moved.py, test_narrow_fix_runner.py, test_5149_test_carry.py."""
import json, os, sys, time
from pathlib import Path
import mechsync, review_log

FILE = "script_heads.jsonl"
MAX_HOPS = 200

def _path(runs=None): return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / FILE

def note(old, new, how, all_points=False, runs=None):
    """A script of the runner pushed `new` on top of `old`. Never raises (no row = the head is reviewed, as before)."""
    if not old or not new or old == new: return False
    try:
        p = _path(runs); p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(time.time()), "old": old, "new": new, "how": how, "all": bool(all_points)}) + "\n")
        return True
    except OSError: return False

def links(runs=None):
    """{pushed head: its row}."""
    try: lines = _path(runs).read_text(encoding="utf-8").splitlines()
    except OSError: return {}
    out = {}
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and r.get("old") and r.get("new"): out[r["new"]] = r
    return out

def chain(git, old, new, main_ref, runs=None):
    """The way back from `new` to `old`: [(head, did all points of a FIX), ...], `old` not in it. None when one step was not made by a script (or cannot be read): a step
    is a recorded push, or a commit with no record that passes the main-merge test of today (mechsync.only_main_moved)."""
    known, cur, out = links(runs), new, []
    while cur != old:
        if len(out) >= MAX_HOPS: return None
        r = known.get(cur)
        if r: out.append((cur, bool(r.get("all")))); cur = r["old"]; continue
        rc, parent = git(["rev-parse", "--verify", "--quiet", cur + "^"]); parent = parent.strip()
        if rc or not parent or not (mechsync.only_clean_merges(git, parent, cur, main_ref) and mechsync.only_main_moved(git, parent, cur, main_ref)): return None
        out.append((cur, False)); cur = parent
    return out

def _verdict(pr, head, runs=None):
    """The newest review verdict on `head`, '' when there is none. A review that ended with no verdict is passed over: it must not hide an earlier FIX."""
    said = [r["verdict"] for r in review_log._review_rows(pr, review_log.rows(runs), head) if r.get("verdict") in review_log.COVERED + ("fix",)]
    return said[-1] if said else ""

def keeps(git, pr, old, new, main_ref, runs=None):
    """True when only scripts changed the PR between the PASSed head `old` and `new`, and every FIX a reviewer gave on the way was done completely by a script
    (a FIX with points left, or an owner question, needs its review)."""
    steps = chain(git, old, new, main_ref, runs)
    if not steps: return False
    done = False                                             # a complete script fix after the head we look at
    for head, all_points in steps:
        v = _verdict(pr, head, runs)
        if v == "purple" or (v == "fix" and not done): return False
        if v == "fix": done = False                          # one script fix answers one FIX
        done = done or all_points
    return True

def fix_done(git, judged, new, main_ref, runs=None):
    """True when the FIX given on head `judged` was done completely by a script and nothing but scripts changed the PR up to `new`."""
    return any(all_points for _, all_points in chain(git, judged, new, main_ref, runs) or [])

def repeats(runs=None, since=0):
    """[(pr, head)] of the model reviews since `since` of a head that recorded script pushes alone made from a PASSed head (a carried row is no review; a joined row is the
    review of another start, which the run only waited for)."""
    known, rows = links(runs), review_log.rows(runs)
    carried, passed, out = {(r.get("pr"), r.get("head")) for r in rows if r.get("kind") == "carry"}, set(), []
    for r in rows:
        if r.get("kind") not in ("review", "rereview"): continue
        key = (r.get("pr"), r.get("head"))
        if key in carried and key not in passed: passed.add(key); continue      # the copied PASS itself
        cur, hops = r.get("head"), 0
        while cur in known and hops < MAX_HOPS:
            cur, hops = known[cur]["old"], hops + 1
            if (r.get("pr"), cur) in passed:
                if r.get("ts", 0) >= since and not r.get("joined"): out.append(key)
                break
        if r.get("verdict") in review_log.PASSES: passed.add(key)
    return out

def count(runs=None, since=0): return len(repeats(runs, since))

def line(runs, since, hours):
    """The count, and which PR and head each one is (the cause can then be looked up)."""
    got = repeats(runs, since)
    return f"SCRIPT-ONLY REPEAT REVIEWS: {len(got)} in the last {hours:g} h (#5719)" + "".join(f"\n  PR {pr} {str(head)[:7]}" for pr, head in got)

def main(argv):
    opts = {"--hours": "48", "--runs": None}; rest = list(argv[1:])
    if argv[:1] != ["count"]: print(__doc__.splitlines()[-2]); return 2
    while rest:
        k = rest.pop(0)
        if k not in opts or not rest: print(f"unknown or incomplete flag: {k}"); return 2
        opts[k] = rest.pop(0)
    try: hours = float(opts["--hours"])
    except ValueError: print(f"--hours must be a number: {opts['--hours']}"); return 2
    print(line(opts["--runs"], time.time() - hours * 3600, hours))
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
