"""#5068 area (f): the real actions of the stuck ladder (stuck_wire.acts) with a fake runner, fake tabs and fake helper modules: nothing is sent, merged or edited, no network.
The safety rule under test: text is NEVER sent to a tab (and it is never restarted) while a permission dialog is open in it, or when the tab cannot be read.
Run: python3 tools/runner/test_stuck_wire.py"""
import os, re, sys, tempfile, types
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")      # before any runner module could be imported
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stuck_wire as W

DIALOG = "Bash command\n  rm tmp.txt\nDo you want to proceed?\n❯ 1. Yes\n  2. No\nEsc to cancel"
did = []
def mod(name, **kw):
    """A stub only with names the real module has at its top level (read as text, never imported): a stub may not hide a function or a text that was removed (CI of 95175240: owner_task.CONTINUE)."""
    src = Path(__file__).with_name(name + ".py").read_text(encoding="utf-8")
    for k in kw: assert re.search(rf"^(?:def {k}\(|{k} *=)", src, re.M), f"{name}.{k} is used by stuck_wire but is not in {name}.py"
    sys.modules[name] = types.SimpleNamespace(**kw)
mod("owner_task", CONTINUE="go on", follow_up_cmd=lambda hc, n, text: [hc, "send", f"owner-task-{n}", text], restart_tab=lambda *a, **k: (did.append("restart") or True, ""))
mod("recover", busy_reason=lambda *a, **k: "", DEFAULT_BUSY_PATTERNS=[])
mod("msg", send=lambda src, to, kind, text: did.append(("msg", to)) or {"rc": 0, "id": "m1"})
mod("hand_review", settle=lambda *a, **k: 0)
mod("merge", merge_pr=lambda pr, **k: did.append(("merge", pr, k)) or (0, "merged"))
mod("card_now", main=lambda a: did.append(("card", a[0])) or 0)

class R:
    HC, CFG, RUNS = "hc", {}, Path(os.environ["RUNNER_RUNS"])
    status, screen = "idle", "All done here."
    @staticmethod
    def hc(*a, **k):
        if a[0] == "read": return (1, "") if R.screen is None else (0, R.screen)
        did.append(("hc", *a[:2])); return 0, ""
    @staticmethod
    def hc_json(*a): return {"terminal": {"status": R.status}} if R.status else None
    @staticmethod
    def gh(*a, **k): did.append(("gh", *a[:3], *a[-2:])); return 0, '{"comments": [], "headRefOid": "new"}'
    @staticmethod
    def run(*a, **k): return 0, ""

A = W.acts(types.SimpleNamespace(R=R, log=lambda t: None, tell=lambda *a: None), 1000)
f = {"item": "owner-task-5068", "issue": 5068, "tab": "t1", "rule": "stalled", "why": "w", "next": "n", "key": "stalled:owner-task-5068"}
def do(rung, status="idle", screen="All done here.", **kw):
    did.clear(); R.status, R.screen = status, screen; ok, line = A[rung]({**f, **kw}); return ok, line, list(did)

BAD = []
# 1. every action that types into a tab or restarts it: nothing at a dialog (by its status, or by its screen), nothing when the tab or its status is unreadable
for rung in ("continue", "status", "restart", "reply"):
    for name, status, screen in (("status blocked", "blocked", "working on it"), ("a dialog on the screen", "idle", DIALOG), ("screen unreadable", "idle", None), ("status unreadable", "", "x")):
        ok, line, acts = do(rung, status, screen)
        if ok is not None or acts: BAD.append(f"{rung} at '{name}': {ok, line, acts}")
    ok, line, acts = do(rung)
    if ok is not True or len(acts) != 1: BAD.append(f"{rung} on a readable tab: {ok, line, acts}")
# 2. a head the merge approver approved: the merge is pinned to exactly that head, whatever the PR's head is now; not approved = the card / approver path, never a merge
ok, line, acts = do("merge_gate", pr=7, head="a" * 40, approved=True)
if ("merge", "7", {"sha": "a" * 40}) not in acts: BAD.append(f"merge not pinned to the approved head: {acts}")
ok, line, acts = do("merge_gate", pr=7, head="a" * 40, approved=False)
if ("card", "7") not in acts or [a for a in acts if a[0] == "merge"]: BAD.append(f"not approved must go to card_now: {acts}")
# 3. a hold with a written reason is not touched and sends nothing by itself; a bare label is taken off; the line is one message to the orchestrator
ok, line, acts = do("unpark", bare=False)
if ok is not None or acts: BAD.append(f"unpark with a written reason: {ok, line, acts}")
ok, line, acts = do("unpark", bare=True)
if ok is not True or acts != [("gh", "issue", "edit", "5068", "--add-label", "ready-for-agent")]: BAD.append(f"unpark of a bare label: off, and ready for a lane: {ok, line, acts}")
ok, line, acts = do("unpark", bare=True, triage=True)
if ok is not True or acts != [("gh", "issue", "edit", "5068", "--remove-label", "blocked")]: BAD.append(f"unpark of an issue that needs triage must not make it ready: {ok, line, acts}")
ok, line, acts = do("line")
if acts != [("msg", "orchestrator")]: BAD.append(f"line: {acts}")

# 4. review of 5089: the REAL tree repair (fake gh). An issue with no state gets `needs-triage` and one comment that says why; at most 5 edits per try; a fault with no safe edit edits nothing
ok, line, acts = do("tree_fix", fault="no-state", fix=[{"n": 5100 + k} for k in range(7)])
edits = [a for a in acts if a[:3] == ("gh", "issue", "edit")]
if ok is not True or [a[3] for a in edits] != [str(5100 + k) for k in range(5)] or any(a[-2:] != ("--add-label", "needs-triage") for a in edits): BAD.append(f"tree_fix no-state: {ok, line, edits}")
if len([a for a in acts if a[:3] == ("gh", "issue", "comment")]) != 5: BAD.append(f"tree_fix: one comment per edited issue: {acts}")
ok, line, acts = do("tree_fix", fault="cycle", fix=[{"n": 5200}])
if ok is not None or [a for a in acts if a[:3] == ("gh", "issue", "edit")]: BAD.append(f"tree_fix on a fault with no safe edit: {ok, line, acts}")
if BAD: print(f"FAIL: {len(BAD)} broken:"); [print(" -", b) for b in BAD]; sys.exit(1)
print("ok: test_stuck_wire")
