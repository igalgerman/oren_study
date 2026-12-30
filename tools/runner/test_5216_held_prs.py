# #5216: the 'PRs wait for review' reminder skips a PR whose task is labelled blocked and a PR with a standing OWNER-ONLY approver REJECT; both stay visible as held.
# python3 tools/runner/test_5216_held_prs.py
import json, os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5216-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import watchdog as W, startup as S

NOW = 1_800_000_000.0
green = [{"status": "COMPLETED", "conclusion": "SUCCESS"}]
H1, H2, CODE = "a" * 40, "b" * 40, "0123456789abcdef"
def pr(n, head=H1, comments=(), verdict=""):
    cs = list(comments) + ([{"body": verdict, "createdAt": "2026-11-26T09:00:00Z"}] if verdict else [])
    return {"number": n, "headRefName": f"lane/{n}", "headRefOid": head, "body": "", "labels": [], "statusCheckRollup": green, "updatedAt": "2026-11-26T09:00:00Z",
            "commits": [{"committedDate": "2026-11-26T08:00:00Z"}], "comments": cs}
reject = lambda n, head, flag="yes": {"body": f"approver PR #{n} head {head} REJECT {CODE}\nOWNER-ONLY: yes" + ("\nOWNER-CARD: secret-or-money" if flag == "yes" else ""), "createdAt": "2026-11-26T08:30:00Z", "author": {"login": "igalgerman"}}

# 901: task blocked, PASS; 902: task blocked, no verdict; 903: a REJECT that is the owner's (#5299: OWNER-CARD) on this head, no PASS; 904: the same, carried over a main merge
# (runner's rcarry record); 905: a REJECT for the worker (no OWNER-CARD line, whatever OWNER-ONLY says); 906: nothing holds it
prs = [pr(901, verdict="VERDICT: PASS"), pr(902), pr(903, comments=[reject(903, H1)]), pr(904, head=H2, comments=[reject(904, H1)]), pr(905, comments=[reject(905, H1, "no")]), pr(906)]
def mark(n, name, text): f = W.R._resume_file(n, name); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
for n in (903, 904, 905): mark(n, f"approver_{H1[:12]}", CODE)
mark(904, f"approver_rcarry_{H2[:12]}", H1)      # what runner._approver_reject_carried writes: only main moved since H1

assert W.owner_rejected_prs(prs, [p["number"] for p in prs]) == {903, 904}

calls = []
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
W.R.gh = lambda *a, **k: (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "[]")
W.open_numbers_with_label = lambda label: set()
W.open_issue_labels = lambda: {901: ["blocked"], 902: ["stuck"]}      # #6594: a stuck task is held like a blocked one
W.pass_waits_for_owner = lambda p, f: False
W.alarm = lambda rule, subj, text, info=False: calls.append((rule, subj))
W.NUDGED_HEADS = Path(tempfile.mkdtemp()) / "nh.json"
W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
W.orch_idle_tick(now=NOW, ts=[])
assert calls == [("WAITING-REVIEW", "prs-905-906")], calls
print("ok #5216 blocked task and OWNER-ONLY REJECT are not a review wait")

runs = Path(os.environ["RUNNER_RUNS"])
kept = json.loads((W.R.RUNS / "held_prs.json").read_text(encoding="utf-8"))
assert kept["prs"] == {"901": "task blocked", "902": "task blocked", "903": "approver: owner only", "904": "approver: owner only"}, kept
(runs / "held_prs.json").write_text(json.dumps({**kept, "at": time.time() - 30}), encoding="utf-8")
t = S.live_state({"prs": [], "open": [], "closed": []}, gh=lambda *a: (1, ""), runs=runs)
assert "held PRs (30 s old): #901 task blocked, #902 task blocked, #903 approver: owner only, #904 approver: owner only" in t, t
(runs / "held_prs.json").write_text(json.dumps({**kept, "at": time.time() - 7200}), encoding="utf-8")
assert "held PRs" not in S.live_state({"prs": [], "open": [], "closed": []}, gh=lambda *a: (1, ""), runs=runs), "an old record is not shown"
print("ok #5216 held PRs are shown by startup.py state")
