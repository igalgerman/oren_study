"""#1224 System health build 3 (H12 of docs/design/1068-system-health.md, section 7.2): the automatic revert PR. Fake git, fake gh, fake clock.
Every condition of the design has a negative test. Run: python3 tools/runner/test_health_revert.py"""
import json, os, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health_revert as RV

HR, DAY = 3600, 86400
NOW = 1_800_000_000
STEP = {"id": "Q3", "t": NOW - 3 * HR, "before": 0, "after": 40}
M = {"c": "r", "v": 45.0, "since": NOW - 3 * HR}
def pr(**kw): return {"number": 500, "sha": "abc123", "ts": NOW - 4 * HR, "paths": ["tools/runner/merge_rules.py", "tools/runner/test_merge_rules.py"], "labels": [], "subject": "Merge rule tweak (#500)", "issues": [480], **kw}

def ok(*a, **kw): return RV.decide(*a, **kw)
assert ok(pr(), "Q3", STEP, M, NOW, {}) == (True, "")

# ---------- one negative test per condition ----------
def no(why, *a, **kw):
    r = RV.decide(*a, **kw)
    assert r[0] is False and why in r[1], (why, r)
no("safety", pr(), "F2", {**STEP, "id": "F2"}, M, NOW, {})                                       # not a safety metric
no("red", pr(), "Q3", STEP, {**M, "c": "y"}, NOW, {})                                              # not red now
no("2 hours", pr(), "Q3", {**STEP, "t": NOW - HR}, {**M, "since": NOW - HR}, NOW, {})              # red for less than 2 h
no("6 hours", pr(ts=NOW - 7 * HR), "Q3", STEP, M, NOW, {})                                         # merged too long ago
no("Tier R", pr(labels=["no-automerge"]), "Q3", STEP, M, NOW, {})
no("Tier R", pr(labels=["owner-merge"]), "Q3", STEP, M, NOW, {})
no("Tier R", pr(paths=["tools/runner/merge.py"]), "Q3", STEP, M, NOW, {})                           # merge gate path
no("only tools/runner", pr(paths=["oren2/talents.js"]), "Q3", STEP, M, NOW, {})
no("only tools/runner", pr(paths=["tools/runner/runner.py", "oren2/core.html"]), "Q3", STEP, M, NOW, {})
no("Tier R", pr(paths=[".github/workflows/tests.yml"]), "Q3", STEP, M, NOW, {})
no("only tools/runner", pr(paths=["tools/runner/config.toml"]), "Q3", STEP, M, NOW, {})            # config permissions
no("revert", pr(subject="Revert \"x\" (#400)"), "Q3", STEP, M, NOW, {})
no("revert", pr(labels=["auto-revert"]), "Q3", STEP, M, NOW, {})
no("later", pr(), "Q3", STEP, M, NOW, {}, later=[{"number": 501, "ts": NOW - 2 * HR, "paths": ["tools/runner/merge_rules.py"]}])   # a later PR touched the same files
assert RV.decide(pr(), "Q3", STEP, M, NOW, {}, later=[{"number": 501, "ts": NOW - 2 * HR, "paths": ["tools/runner/lanes.py"]}])[0], "a later PR on other files does not block"
assert RV.decide(pr(), "Q3", STEP, M, NOW, {}, later=[{"number": 499, "ts": NOW - 9 * HR, "paths": ["tools/runner/merge_rules.py"]}])[0], "an EARLIER PR does not block"
no("one a day", pr(), "Q3", STEP, M, NOW, {"last_revert": NOW - 5 * HR})
assert RV.decide(pr(), "Q3", STEP, M, NOW, {"last_revert": NOW - 25 * HR})[0]
no("sha", pr(sha=""), "Q3", STEP, M, NOW, {})
no("safety", pr(), "calls_per_pass", STEP, M, NOW, {})                                            # a bench number, not a health metric (H11 guards it)
import sys as _sys                                                                                  # #1224 review: the runner's Tier R list cannot be read = refuse
_rn = _sys.modules.get("runner"); _sys.modules["runner"] = None
try: no("Tier R", pr(), "Q3", STEP, M, NOW, {})
finally:
    if _rn is None: _sys.modules.pop("runner", None)
    else: _sys.modules["runner"] = _rn
assert RV.decide(pr(), "Q3", STEP, M, NOW, {})[0], "the runner list is back: allowed again"
for sid in ("Q2", "Q3", "C3", "F7"): assert RV.decide(pr(), sid, {**STEP, "id": sid}, M, NOW, {})[0], sid

# ---------- consider: opens ONE PR through fakes ----------
class Fake:
    def __init__(self, revert_rc=0): self.calls, self.gh_calls, self.revert_rc = [], [], revert_rc
    def git(self, args, cwd=None):
        self.calls.append(list(args))
        if args[:1] == ["revert"]: return self.revert_rc, "conflict" if self.revert_rc else "ok"
        return 0, "ok"
    def gh(self, path, method="GET", fields=None):
        self.gh_calls.append((method, path, fields)); return {"number": 612, "html_url": "https://example/pull/612"}
def env(f, **kw): return {"git": f.git, "gh": f.gh, "repo": "o/r", "later": [], "tmp": lambda: "/tmp/wt-fake", "log": lambda *a: None, **kw}

f, st = Fake(), {}
res = RV.consider(pr(), "Q3", STEP, M, NOW, st, env(f))
assert res["opened"] == 612, res
assert ["revert", "--no-edit", "abc123"] in f.calls, f.calls
pushes = [c for c in f.calls if c[:1] == ["push"]]
assert len(pushes) == 1 and "auto-revert/500" in pushes[0] and not any("force" in a or a == "-f" for a in pushes[0]), pushes
posted = [c for c in f.gh_calls if c[0] == "POST" and c[1].endswith("/pulls")]
assert len(posted) == 1 and posted[0][2]["base"] == "main" and posted[0][2]["head"] == "auto-revert/500", f.gh_calls
assert "Q3" in posted[0][2]["body"] and "#500" in posted[0][2]["body"], "the evidence is in the body"
lab = [c for c in f.gh_calls if c[1].endswith("/issues/612/labels")]
assert lab and set(lab[0][2]["labels[]"]) == {"auto-revert", "express"}, "an ordinary PR (design 7.2): auto-revert + express, not Tier R"
assert not any("merge" in c[1] and c[0] in ("PUT", "POST") and "pulls" in c[1] and c[1].endswith("/merge") for c in f.gh_calls), "never merges"
assert st["last_revert"] == NOW and st["revert"]["pr"] == 612 and st["revert"]["orig"] == 500
assert RV.consider(pr(), "Q3", STEP, M, NOW + 60, st, env(f))["opened"] is None, "second one the same day"
# unclean revert: no PR, nothing pushed, the worktree is removed
f2, st2 = Fake(revert_rc=1), {}
res = RV.consider(pr(), "Q3", STEP, M, NOW, st2, env(f2))
assert res["opened"] is None and "unclean" in res["why"], res
assert not [c for c in f2.calls if c[:1] == ["push"]] and not f2.gh_calls and ["revert", "--abort"] in f2.calls and "last_revert" not in st2
assert any(c[:2] == ["worktree", "remove"] for c in f2.calls), "the temp worktree is always removed"
# a failing condition runs no git at all
f3 = Fake()
assert RV.consider(pr(labels=["owner-merge"]), "Q3", STEP, M, NOW, {}, env(f3))["opened"] is None and f3.calls == [] and f3.gh_calls == []

# ---------- follow-up: no improvement 2 h after the revert merges -> reopen the original issue ----------
st = {"revert": {"pr": 612, "id": "Q3", "orig": 500, "issues": [480], "opened": NOW}}
calls = []
e = {"pr_merged_at": lambda n: NOW + HR, "reopen": lambda n, text: calls.append((n, text)), "log": lambda *a: None}
RV.followup(st, {"Q3": {"c": "r", "v": 45}}, NOW + 2 * HR, e)
assert calls == [] and "revert" in st, "less than 2 h after the merge: wait"
RV.followup(st, {"Q3": {"c": "r", "v": 45}}, NOW + 3 * HR + 60, e)
assert calls and calls[0][0] == 480 and "#612" in calls[0][1] and "revert" not in st, calls
st = {"revert": {"pr": 612, "id": "Q3", "orig": 500, "issues": [480], "opened": NOW}}; calls.clear()
RV.followup(st, {"Q3": {"c": "g", "v": 0}}, NOW + 4 * HR, e)
assert calls == [] and "revert" not in st, "improved: done, nothing reopened"
st = {"revert": {"pr": 612, "id": "Q3", "orig": 500, "issues": [480], "opened": NOW}}
RV.followup(st, {"Q3": {"c": "r"}}, NOW + 4 * HR, {**e, "pr_merged_at": lambda n: None})
assert "revert" in st and not calls, "revert PR not merged yet: wait"
st = {"revert": {"pr": 612, "id": "Q3", "orig": 500, "issues": [480], "opened": NOW - 3 * DAY}}
RV.followup(st, {"Q3": {"c": "r"}}, NOW, {**e, "pr_merged_at": lambda n: None})
assert "revert" not in st, "a revert PR that never merged is forgotten after 2 days"

# ---------- the never list: the source has no merge call, no force push, no oren2 ----------
src = (Path(__file__).parent / "health_revert.py").read_text(encoding="utf-8")
for bad in ("--force", "force-with-lease", "gh pr merge", "auto_merge", "}/merge", "anthropic"):
    assert bad not in src, f"health_revert.py must not contain {bad!r}"
print("OK test_health_revert")
