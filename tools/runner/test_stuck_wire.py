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
    did.clear(); R.status, R.screen = status, screen; ok, line = A[rung]({**f, **kw})[:2]; return ok, line, list(did)      # a third element "progress" = no try of the item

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

# 3b. #5363: the restart goes through the terminal seam: the argv starts with term_adapter.CMD and each command reaches R.hc with 60 s; R.run is not used
import term_adapter
seen, ran, back = [], [], []
def restart_fake(hc, issue, row, run): back.append((hc, run([hc, "run", "owner-task-5068"]))); return True, ""
real = sys.modules["owner_task"].restart_tab, R.__dict__["hc"], R.__dict__["run"]
def hc_fake(*a, **k):
    if a[0] == "read": return 0, "All done here."
    seen.append((a, k)); return 7, ""
sys.modules["owner_task"].restart_tab, R.hc, R.run = restart_fake, staticmethod(hc_fake), staticmethod(lambda *a, **k: ran.append(a) or (0, ""))
do("restart")
sys.modules["owner_task"].restart_tab, R.hc, R.run = real
if back != [(term_adapter.CMD, 7)] or seen != [(("run", "owner-task-5068"), {"timeout": 60})] or ran: BAD.append(f"restart must go through runner.hc (seam): {back, seen, ran}")

# 4. review of 5089: the REAL tree repair (fake gh). An issue with no state gets `needs-triage` and one comment that says why; at most 5 edits per try; a fault with no safe edit edits nothing
ok, line, acts = do("tree_fix", fault="no-state", fix=[{"n": 5100 + k} for k in range(7)])
edits = [a for a in acts if a[:3] == ("gh", "issue", "edit")]
if ok is not True or [a[3] for a in edits] != [str(5100 + k) for k in range(5)] or any(a[-2:] != ("--add-label", "needs-triage") for a in edits): BAD.append(f"tree_fix no-state: {ok, line, edits}")
if len([a for a in acts if a[:3] == ("gh", "issue", "comment")]) != 5: BAD.append(f"tree_fix: one comment per edited issue: {acts}")
ok, line, acts = do("tree_fix", fault="cycle", fix=[{"n": 5200}])
if ok is not None or [a for a in acts if a[:3] == ("gh", "issue", "edit")]: BAD.append(f"tree_fix on a fault with no safe edit: {ok, line, acts}")
# review of 5089 round 2: per-issue tries (the 2 left over get theirs, then nothing until an hour passed); the blocker-line repair through tree_fix itself, with "no such issue" for a missing number
ok, line, acts = do("tree_fix", fault="no-state", fix=[{"n": 5100 + k} for k in range(7)])
if ok is not True or [a[3] for a in acts if a[:3] == ("gh", "issue", "edit")] != ["5105", "5106"]: BAD.append(f"tree_fix: the rest of the class gets its turn: {ok, line, acts}")
ok, line, acts = do("tree_fix", fault="no-state", fix=[{"n": 5100 + k} for k in range(7)])
if ok is not None or acts: BAD.append(f"tree_fix: each issue tried once, the second try only after an hour: {ok, line, acts}")
if A["tree_fix"]({**f, "fault": "no-state", "fix": [{"n": 5100 + k} for k in range(7)]})[2:] != ("wait",): BAD.append("tree_fix (review of 5332): every issue just tried = wait, no try of the item")
if A["tree_fix"]({**f, "fault": "no-state", "fix": [{"n": 5101}]})[2:] != ("wait",) or W.acts(types.SimpleNamespace(R=R, log=lambda t: None, tell=lambda *a: None), 1000 + W.TREE_RETRY_S)["tree_fix"]({**f, "fault": "no-state", "fix": [{"n": 5101}]})[2:] != ("progress",):
    BAD.append("tree_fix: an edit that changed something says progress; the second try comes after an hour")
_late = W.acts(types.SimpleNamespace(R=R, log=lambda t: None, tell=lambda *a: None), 1000 + 2 * 86400)["tree_fix"]({**f, "fault": "no-state", "fix": [{"n": 5100}, {"n": 5101}]})
if _late[0] is not True or _late[2:] != ("progress",): BAD.append(f"tree_fix (review of 5332): tries older than a day are dropped, so a fault back later is repaired again: {_late}")
ok, line, acts = do("tree_fix", fault="ready-unpickable", fix=[{"n": 5400, "need": ["lane", "model"]}])      # the lane / model repair: the filing rule's defaults
lab = [a[-1] for a in acts if a[:3] == ("gh", "issue", "edit")]
if ok is not True or len(lab) != 1 or not any(x.startswith("model:") for x in lab[0].split(",")) or not set(lab[0].split(",")) & {"core", "pack", "review"}: BAD.append(f"tree_fix ready-unpickable: a lane and a model label: {ok, line, acts}")
real_gh = R.gh
def gh2(*a, **k):
    did.append(("gh", *a[:3], *a[-2:]))
    if a[:2] == ("issue", "view"): return 0, '{"state": "OPEN", "body": "Blocked by: #900\\ntext", "labels": []}'
    return 0, ""
R.gh = staticmethod(gh2)
did.clear(); res = A["tree_fix"]({**f, "fault": "blocker-missing", "fix": [{"n": 5300, "blockers": [900]}]})
R.gh = real_gh
said = [x for x in did if x[:3] == ("gh", "issue", "comment")]
if res[0] is not True or [x for x in did if x[:3] == ("gh", "issue", "edit")][:1] == [] or not said or "no such issue" not in said[0][-1] or " closed," in said[0][-1]:
    BAD.append(f"tree_fix blocker-missing: the line is cleaned and the comment says 'no such issue': {res, did}")
# review of 5351 round 2 (live 23 Dec 02:20): a repair cut with the watchdog step (every command skipped) is no try of the issue: it is tried again on the next pass
Wc = types.SimpleNamespace(R=R, log=lambda t: None, tell=lambda *a: None, mem={})
R.gh = staticmethod(lambda *a, **k: (124, "skipped: this watchdog step was abandoned (#3669)")); R.step_cancelled = staticmethod(lambda: True)
cut = W.acts(Wc, 5000)["tree_fix"]({**f, "fault": "blocker-closed", "fix": [{"n": 5293, "blockers": [5134]}]})
R.gh = real_gh; R.step_cancelled = staticmethod(lambda: False)
if cut[0] is not None or cut[2:] != ("wait",) or "blocker-closed:5293" in Wc.mem.get("tree_tried", {}): BAD.append(f"tree_fix cut with the step: wait, no try kept: {cut, Wc.mem}")
def gh3(*a, **k):
    did.append(("gh", *a[:3], *a[-2:]))
    if a[:2] == ("issue", "view"): return 0, ('{"state": "CLOSED", "body": "", "labels": []}' if a[2] == "5134" else '{"state": "OPEN", "body": "Blocked by: #5134, #4956\\ntext", "labels": []}')
    return 0, ""
R.gh = staticmethod(gh3); again = W.acts(Wc, 5060)["tree_fix"]({**f, "fault": "blocker-closed", "fix": [{"n": 5293, "blockers": [5134]}]}); R.gh = real_gh
if again[0] is not True: BAD.append(f"tree_fix after a cut pass: tried again at once and done: {again}")
# review of 5351 round 3: cut twice in a row, the try stays (an issue whose repair is always cut still runs out of tries)
Wd = types.SimpleNamespace(R=R, log=lambda t: None, tell=lambda *a: None, mem={})
R.gh = staticmethod(lambda *a, **k: (124, "skipped")); R.step_cancelled = staticmethod(lambda: True)
for t_ in (6000, 6060): W.acts(Wd, t_)["tree_fix"]({**f, "fault": "blocker-closed", "fix": [{"n": 5160, "blockers": [5134]}]})
R.gh = real_gh; R.step_cancelled = staticmethod(lambda: False)
if (Wd.mem["tree_tried"].get("blocker-closed:5160") or [0])[0] != 1 or "cut|blocker-closed:5160" in Wd.mem["tree_tried"]: BAD.append(f"tree_fix cut twice in a row: one try kept: {Wd.mem}")
if BAD: print(f"FAIL: {len(BAD)} broken:"); [print(" -", b) for b in BAD]; sys.exit(1)
print("ok: test_stuck_wire")
