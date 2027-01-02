"""#5915 (replaces #2328's per-sha group): every main commit queued its own full run and the queue held back PR tests. All main runs share ONE group:
GitHub keeps at most 1 running + 1 pending of a group, so a newer main commit cancels the older run that has not started, without needing a runner.
A running one is never cancelled (cancel-in-progress stays off for main), so deploy.yml still gets its successful push run (#192)."""
import re, sys, pathlib

txt = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/tests.yml").read_text(encoding="utf-8")
m = re.search(r"^concurrency:\n\s+group:\s*(.+)$", txt, re.M)
assert m, "tests.yml has no concurrency group"
group = m.group(1)
assert "github.ref" in group and "github.sha" not in group, "one group per ref: a per-sha group on main queues a full run for every commit (#5915): " + group
assert re.search(r"cancel-in-progress:\s*\$\{\{\s*github.ref != 'refs/heads/main'", txt), "cancel-in-progress must stay off for main"

# --- simulation: 3 merges within 10 min. The running one and the newest keep their run, the superseded waiting one is cancelled.
# GitHub rule: per concurrency group at most 1 running + 1 pending; a newer run of the group cancels the PENDING one
# (and the running one only when cancel-in-progress is true). The group and cancel-in-progress come from tests.yml itself.
def expr(raw, sha, ref, draft=None):
    """Evaluates the `${{ ... }}` parts of a workflow value for a push to `ref` (only ==, !=, &&, ||, true, contains(), github.sha, github.ref, the PR's draft flag, the pushed commit's message).
    A sha that starts with 'g' is a squash commit of a tested group (#6813)."""
    raw = re.sub(r"\s+#.*$", "", raw)
    message = f"Title (#{sha})\n\nMerge-group: {'a' * 40}" if sha.startswith("g") else f"Title (#{sha})"
    def one(m):
        e = m.group(1).replace("&&", " and ").replace("||", " or ").replace("github.event.pull_request.draft", "DRAFT").replace("github.event.head_commit.message", "MESSAGE").replace("true", "True").replace("github.sha", "SHA").replace("github.ref", "REF")
        return str(eval(e, {"__builtins__": {}}, {"SHA": sha, "REF": ref, "DRAFT": draft, "MESSAGE": message, "contains": lambda text, part: part in text}))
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

res = simulate(txt, ["s1", "s2", "s3"])
assert res == {"s1": "success", "s2": "cancelled", "s3": "success"}, "running run and newest commit finish, the superseded waiting one is cancelled: " + str(res)
# merges faster than a run never starve deploy: the running one always finishes, and so does the last
many = simulate(txt, [f"s{i}" for i in range(12)])
assert many["s0"] == many["s11"] == "success" and list(many.values()).count("success") >= 3, many
# #6813: the squash commits of a tested group: each cancels the run of the one before it, only the last keeps its run (`reuse` ends it within a minute); a normal merge after them waits as before
grouped = simulate(txt, ["g1", "g2", "g3", "g4"])
assert grouped == {"g1": "cancelled", "g2": "cancelled", "g3": "cancelled", "g4": "success"}, grouped
after = simulate(txt, ["g1", "g2", "s3"]); assert after["g2"] == after["s3"] == "success", after
# a PR branch keeps ONE group per ref and cancels its older runs
pr = simulate(txt, ["s1", "s2", "s3"], ref="refs/pull/7/merge")
assert list(pr.values()).count("success") == 1 and pr["s3"] == "success", "PR runs of one ref must cancel each other: " + str(pr)
# #2468: marking a draft ready starts a second run on the SAME head. If it cancelled the draft run, that run's failed `tests-draft` would stay on the head for good
# (the ready run reports `tests`), so the two never share a group; a newer push still cancels the older run of its own kind.
G = lambda sha, draft: expr(group, sha, "refs/pull/7/merge", draft)
assert G("s1", True) != G("s1", False), "the ready run must not cancel the draft run of the same head"
assert G("s1", True) == G("s2", True) and G("s1", False) == G("s2", False), "a newer push cancels the older run"
assert expr(group, "s1", "refs/heads/main") == expr(group, "s2", "refs/heads/main") == "tests-refs/heads/main", "every main commit is in one group"
print("ok")
