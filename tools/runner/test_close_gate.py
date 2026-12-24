"""#5385: a game issue merged outside a runner run: one command runs the closing gate (finish_issue) with no model run.
Run: python3 tools/runner/test_close_gate.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-closegate-"); os.environ["OREN_TEST"] = "1"
import json, sys
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import runner as r
import close_gate as C

r.reopened_at = lambda n: ""; r.tell_orchestrator = lambda t: None; r.run_log_reason = lambda n, why: None
r.set_labels = lambda n, add=(), remove=(): None; r.merged_proof = lambda n: ""
r.issue_closed_live = lambda n, cached: cached
calls, said, checks = [], [], []
world = {}
def setup(labels=("pack",), comments=(), live=(True, "LIVE: production smoke ok"), open_prs=(), merged=12, game=True):
    calls.clear(); said.clear(); checks.clear()
    def gh(*a, **k):
        calls.append(a)
        if a[:2] == ("issue", "view"):
            return 0, json.dumps({"labels": [{"name": x} for x in labels], "state": "OPEN", "comments": [{"body": c, "author": {"login": r.trust.OWNER}} for c in comments]})
        return 0, ""
    r.gh = gh; r.merged_is_game = lambda n: game
    r.live_proof_retry = lambda *a, **k: checks.append(1) or live
    r.remote.open_prs = lambda n, run=None: [{"number": p} for p in open_prs]
    r.remote.pr_where = lambda n, run=None, state="open", **k: (merged, "lane/1", r.REPO) if merged else (None, None, None)
closed = lambda: [c for c in calls if c[:2] == ("issue", "close")]
wrote = lambda: [c for c in calls if c[:2] != ("issue", "view")]

setup(); assert C.close(1614, say=said.append) == 0 and closed() and "\nLIVE: production smoke ok" in closed()[0][-1], (calls, said)
# refusals: nothing is checked or written, and the reason is said
for kw, word in (({"open_prs": (13,)}, "open PR"), ({"merged": None}, "no merged PR"), ({"game": False}, "not a game issue")):
    setup(**kw); assert C.close(1614, say=said.append) == 1 and not wrote() and not checks and word in said[-1], (kw, calls, said)
def refused(*a, **k): raise r.remote.ReadRefused("GitHub read refused: budget")
for name in ("open_prs", "pr_where"):
    setup(); setattr(r.remote, name, refused)
    assert C.close(1614, say=said.append) == 1 and not wrote() and not checks and "refused" in said[-1], (name, said)
# the existing gates hold: a failed or unrun check, main-red and a missing CAUSES line never close
for kw in ({"live": (False, "LIVE check FAILED")}, {"live": (None, "LIVE check could not run")}, {"labels": ("main-red",)}, {"labels": ("owner-reported",)}):
    setup(**kw); assert C.close(1614, say=said.append) == 1 and not closed() and "not closed" in said[-1], (kw, calls, said)
assert C.main([]) == 2 and C.main(["x"]) == 2 and C.main(["1", "--force"]) == 2
setup(); assert C.main(["#1614"]) == 0 and closed()
# the orchestrator's doc names the command where the closing rule is
doc = (r.ROOT / "docs" / "agents" / "orchestrator-reference.md").read_text(encoding="utf-8")
assert any("Close on merge + deploy" in l and "close_gate.py" in l for l in doc.splitlines())
print("ok test_close_gate")
