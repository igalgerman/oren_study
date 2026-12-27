"""#2328: a push to main must never have its `tests` run cancelled by a newer merge.
`cancel-in-progress: false` is not enough: GitHub still cancels the PENDING run of
the same group when a newer one queues, so deploy.yml (needs a green push run)
never fires. Main runs must therefore get a group of their own per commit sha."""
import re, sys, pathlib

txt = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/tests.yml").read_text(encoding="utf-8")
m = re.search(r"^concurrency:\n\s+group:\s*(.+)$", txt, re.M)
assert m, "tests.yml has no concurrency group"
group = m.group(1)
assert "github.sha" in group, "main push runs share one group per ref: a newer merge cancels the queued run (#2328): " + group
assert "refs/heads/main" in group, "the per-sha group must apply only to main (PR runs keep one group per ref): " + group
assert "github.ref" in group, "PR runs must still group by ref: " + group
assert re.search(r"cancel-in-progress:\s*\$\{\{\s*github.ref != 'refs/heads/main'", txt), "cancel-in-progress must stay off for main"

# --- simulation (#2328): 3 merges within 10 min must ALL keep their own tests run.
# GitHub rule: per concurrency group at most 1 running + 1 pending; a newer run of the group cancels the PENDING one
# (and the running one only when cancel-in-progress is true). The group and cancel-in-progress come from tests.yml itself.
def expr(raw, sha, ref, draft=None):
    """Evaluates the `${{ ... }}` parts of a workflow value for a push to `ref` (only ==, !=, &&, ||, true, github.sha, github.ref, the PR's draft flag)."""
    raw = re.sub(r"\s+#.*$", "", raw)
    def one(m):
        e = m.group(1).replace("&&", " and ").replace("||", " or ").replace("github.event.pull_request.draft", "DRAFT").replace("true", "True").replace("github.sha", "SHA").replace("github.ref", "REF")
        return str(eval(e, {"__builtins__": {}}, {"SHA": sha, "REF": ref, "DRAFT": draft}))
    return re.sub(r"\$\{\{\s*(.*?)\s*\}\}", one, raw).strip()

def simulate(txt, shas, ref="refs/heads/main", minutes_each=15):
    """One merge per 3 min (3 merges in 6 min); a run takes `minutes_each`. -> {sha: 'success'|'cancelled'}"""
    gm = re.search(r"^concurrency:\n\s+group:\s*(.+)$", txt, re.M)
    cm = re.search(r"^\s+cancel-in-progress:\s*(.+)$", txt, re.M)
    cancel_running = lambda sha: expr(cm.group(1), sha, ref) == "True"
    out, groups, t = {}, {}, 0       # groups[g] = {"running": (sha, end) | None, "pending": sha | None}
    events = [(i * 3, sha) for i, sha in enumerate(shas)]
    clock = 0
    def advance(to):
        for g in groups.values():
            while g["running"] and g["running"][1] <= to:
                out[g["running"][0]] = "success"; end = g["running"][1]
                g["running"] = (g["pending"], end + minutes_each) if g["pending"] else None; g["pending"] = None
    for at, sha in events:
        advance(at)
        g = groups.setdefault(expr(gm.group(1), sha, ref), {"running": None, "pending": None})
        if g["running"] is None: g["running"] = (sha, at + minutes_each)
        else:
            if cancel_running(sha): out[g["running"][0]] = "cancelled"; g["running"] = (sha, at + minutes_each)
            else:
                if g["pending"]: out[g["pending"]] = "cancelled"       # the queued run is replaced
                g["pending"] = sha
    advance(10_000)
    return out

shas = ["s1", "s2", "s3"]
res = simulate(txt, shas)
assert res == {s: "success" for s in shas}, "3 merges within 10 min: every one must keep and finish its own tests run: " + str(res)
# the simulation itself must catch the old config (one group per ref): the 2nd merge's queued run is cancelled by the 3rd
old = txt.replace("tests-${{ github.ref == 'refs/heads/main' && github.sha || github.ref }}", "tests-${{ github.ref }}")
assert old != txt and simulate(old, shas).get("s2") == "cancelled", "simulation does not detect the old shared group"
# a PR branch keeps ONE group per ref and cancels its older runs
pr = simulate(txt, shas, ref="refs/pull/7/merge")
assert list(pr.values()).count("success") == 1 and pr["s3"] == "success", "PR runs of one ref must cancel each other: " + str(pr)
# #2468: marking a draft ready starts a second run on the SAME head. If it cancelled the draft run, that run's failed `tests-draft` would stay on the head for good
# (the ready run reports `tests`), so the two never share a group; a newer push still cancels the older run of its own kind.
G = lambda sha, draft: expr(group, sha, "refs/pull/7/merge", draft)
assert G("s1", True) != G("s1", False), "the ready run must not cancel the draft run of the same head"
assert G("s1", True) == G("s2", True) and G("s1", False) == G("s2", False), "a newer push cancels the older run"
assert expr(group, "s1", "refs/heads/main") == "tests-s1", "main keeps its group per sha"
print("ok")
