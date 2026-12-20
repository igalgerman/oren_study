"""#4345 part 3B (design 4.8, 16 part 3B, as changed by D2): every action is proposed by one AI and checked by a separate Opus reviewer; both agree = applied with a
backup log and undo; otherwise the task stays as it is. Run: python3 tools/runner/test_groom_observer.py. Fake gh, fake proposer, fake reviewer (OREN_TEST)."""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_review as GR, groom_ladder as GL, hygiene_log as HL, groom_fake as K
from groom_fake import NOW, issue, FakeGH, line, merged_pr
G.CHECKED_MIN = 0                                   # #4715: these tests run with the gate open (the gate is tested in test_groom.py)

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

ROOT = Path(tempfile.mkdtemp(prefix="groom-root-"))
SECRET = "PROPOSER-REASON-NEVER-SHOWN"
close1 = line(issue=1, action="CLOSE", rule=1, reason=SECRET, evidence=[{"type": "pr", "ref": 5}])

def go(issues, decisions, review=None, prs=(), runs=None, mode="on", world=None, events=()):
    gh = FakeGH(issues); K.flags(groom=mode); K.PROMPTS.clear()
    r = K.setup(G, gh, prs=prs, propose=lambda t: (True, decisions, 10), review=review or K.confirm_all, root=ROOT, runs=runs, world=world, events=events)
    return gh, G.run("nightly", NOW, r), r

# both keys agree = applied, with the backup log and the undo
gh, rec, r = go([issue(1)], close1, prs=[merged_pr(5, 9)])
check("both agree: applied", gh.issues[1]["state"] == "CLOSED" and rec["applied"] == 1)
ent = [e for e in HL.read(0, Path(r) / HL.NAME) if e.get("source") == "groomer"]
check("applied with a backup snapshot for the undo", ent and ent[0]["undo"]["snap"]["1"]["body"] == issue(1)["body"], ent)
# the reviewer never sees the proposer's reason and gets the facts resolved by script
eff, text = K.PROMPTS[0]
check("the reviewer never sees the proposer's answer", SECRET not in text)
check("the reviewer gets the raw facts: the PR and its files", "merged PR #5" in text and "tools/runner/x.py" in text, text[-500:])
check("the reviewer's stance is to defend the task", "DEFEND the task" in text)
check("the reviewer is a separate read-only session with the read-only mark", text.startswith(__import__("owner_order").LANE_A_MARK))

# the reviewer rejects = unchanged; the rejection is kept with the fingerprint and blocks the same action on the same facts
runs = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1)], close1, review=K.reject_all, prs=[merged_pr(5, 9)], runs=runs)
check("reviewer rejects: nothing changes", gh.issues[1]["state"] == "OPEN" and not gh.writes() and rec["rejected"] == 1)
rj = G._jsonl(Path(runs) / GR.REJ)
check("the rejection is stored with its fingerprint", rj and rj[0]["issue"] == 1 and rj[0]["fp"], rj)
st = G._read(Path(runs) / G.STATE, {}); st["judged"] = {}; G._write(Path(runs) / G.STATE, st)
seen = []
gh2 = FakeGH([issue(1)]); K.setup(G, gh2, prs=[merged_pr(5, 9)], propose=lambda t: (seen.append(t) or (True, close1, 10)), review=K.confirm_all, root=ROOT, runs=runs)
rec2 = G.run("nightly", NOW + 8 * 86400, runs)
check("the proposer is shown the past rejection", seen and "PAST REJECTIONS" in seen[0])
check("the same action on the same facts is not proposed again", gh2.issues[1]["state"] == "OPEN" and "rejected the same action" in json.dumps(rec2["dropped"]), rec2["dropped"])
# an answer with no verdict, or an unreadable one, counts as no
gh, rec, r = go([issue(1)], close1, review=lambda t, e: (True, "I think it is fine", 10), prs=[merged_pr(5, 9)])
check("no verdict = the task stays", gh.issues[1]["state"] == "OPEN" and rec["rejected"] == 1)

# a dead reviewer: the proposal is pending (not judged), blocks nothing, and after 8 h expires with ONE alarm
runs = tempfile.mkdtemp(prefix="groom-runs-"); K.ALARMS.clear()
gh, rec, r = go([issue(1)], close1, review=lambda t, e: (False, "timeout", 0), prs=[merged_pr(5, 9)], runs=runs)
check("dead reviewer: nothing applied", gh.issues[1]["state"] == "OPEN" and not gh.writes())
check("dead reviewer: the task is not marked judged (it is judged again next run)", "1" not in (G._read(Path(runs) / G.STATE, {}).get("judged") or {}))
check("dead reviewer: pending", "1:CLOSE" in G._read(Path(runs) / GR.PENDING, {}))
GR.expire_pending(NOW + GR.PENDING_S - 60, runs, lambda s, t: K.ALARMS.append((s, t)))
check("pending does not expire before 8 h", not K.ALARMS)
GR.expire_pending(NOW + GR.PENDING_S + 60, runs, lambda s, t: K.ALARMS.append((s, t))); GR.expire_pending(NOW + GR.PENDING_S + 600, runs, lambda s, t: K.ALARMS.append((s, t)))
check("pending over 8 h expires with ONE alarm", [s for s, _ in K.ALARMS] == ["groom-pending"])

# decoys: proposals that failed the evidence check are shown unmarked, never applied; a confirmed decoy is a measured miss
bad = line(issue=2, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 777}])      # PR 777 is not merged: fails the script check
runs = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1), issue(2)], close1 + "\n" + bad, prs=[merged_pr(5, 9)], runs=runs)
eff, text = K.PROMPTS[0]
check("a decoy is shown to the reviewer", "Issue #2" in text and text.count("=== ITEM") == 2, text[:300])
check("the decoy is unmarked", "decoy" not in text.lower())
check("a decoy is never applied, even when confirmed", gh.issues[2]["state"] == "OPEN" and gh.issues[1]["state"] == "CLOSED")
s = GR.stats(NOW, runs)
check("a confirmed decoy is counted as a miss", s["decoys"] == 1 and s["decoys_confirmed"] == 1, s)
st = G._read(Path(runs) / GR.STATE, {}); st["decoys"] = {G.day(NOW): GR.DECOYS_A_DAY}; G._write(Path(runs) / GR.STATE, st)
st2 = G._read(Path(runs) / G.STATE, {}); st2["judged"] = {}; G._write(Path(runs) / G.STATE, st2)
gh2 = FakeGH([issue(2), issue(3)]); K.PROMPTS.clear()
K.setup(G, gh2, propose=lambda t: (True, bad + "\n" + line(issue=3, action="IMPORTANCE", importance="low"), 1), review=K.confirm_all, root=ROOT, runs=runs)
G.run("nightly", NOW + 600, runs)
check("at most 3 decoys a day", K.PROMPTS and "Issue #2" not in K.PROMPTS[0][1], K.PROMPTS)

# Opus medium for ordinary tasks; Opus high for careful, game and the owner's tasks (one call per effort)
gh, rec, r = go([issue(1), issue(2, labels=("creator:agent", "express", "P2"))], line(issue=1, action="IMPORTANCE", importance="low") + "\n" + line(issue=2, action="IMPORTANCE", importance="high"))
effs = sorted(e for e, _ in K.PROMPTS)
check("ordinary: medium, careful: high", effs == ["high", "medium"] and "Issue #2" in dict((e, t) for e, t in K.PROMPTS)["high"], effs)
check("the real reviewer call is Opus at the effort of the group", "G.ask(txt, \"groom-review\", \"opus\", e)" in (HERE / "groom_review.py").read_text(encoding="utf-8"))

# a careful task gets an extra key: a close of a careful task nobody started also needs the worker's verified NOT-NEEDED
car = issue(1, labels=("creator:agent", "express", "P2"))
gh, rec, r = go([car], close1, prs=[merged_pr(5, 9)])
check("careful close with no worker NOT-NEEDED: not applied", gh.issues[1]["state"] == "OPEN" and "NOT-NEEDED" in json.dumps(rec["dropped"]), rec["dropped"])
gh, rec, r = go([car], close1, prs=[merged_pr(5, 9)], events=[{"issue": 1, "event": "not_needed", "by": "worker", "ok": True, "ts": NOW - 60}])
check("careful close with the worker's NOT-NEEDED: applied after both keys", gh.issues[1]["state"] == "CLOSED", rec["dropped"])

# hands-off (D5 protected) and running (D6) tasks are never acted on, whatever both keys say
for name, iss in (("protected", issue(1, body="## Acceptance\n- [ ] rotate the API key and the secret token\n")), ("running", issue(1, labels=("creator:agent", "in-progress")))):
    gh, rec, r = go([iss], close1, prs=[merged_pr(5, 9)])
    check(f"{name}: never applied, never sent to review, never asked", gh.issues[1]["state"] == "OPEN" and not K.PROMPTS and rec["questions"] == 0, rec)

# a merge or fold rewrites the TARGET's body: a running or protected target is never touched; an owner or game target is only a question (D4-D6, rule 18)
SUB = "## Acceptance\n- [ ] the lane panel is tidy in tools/runner/x.py\n"
TGT = {"running": dict(labels=("creator:agent", "in-progress", "P2")), "protected": dict(body=SUB + "- [ ] rotate the API key and the secret token\n"),
       "owner": dict(labels=("owner-order", "P2")), "game": dict(labels=("creator:followup", "game", "P2"))}
for tname, kw in TGT.items():
    for act in ("MERGE-INTO", "FOLD-LEFTOVER"):
        tgt = issue(2, **{"body": SUB, **kw}); src = issue(1, body=SUB)
        new = tgt["body"] + "- [ ] FOLDED TEXT\n"
        gh, rec, r = go([src, tgt], line(issue=1, action=act, target=2, new_text=new, rule=2, evidence=[{"type": "issue", "ref": 2}]))
        tag = f"{act} into a {tname} target"
        check(f"{tag}: the target's body is never rewritten", gh.issues[2]["body"] == tgt["body"] and not any(c[0][1:3] == ["edit", "2"] for c in gh.calls), gh.calls)
        check(f"{tag}: the source stays open", gh.issues[1]["state"] == "OPEN" and rec["applied"] == 0, rec)
        if tname in ("owner", "game"):
            q = G._read(Path(r) / __import__("owner_classes").STATE, {}).get("waiting") or {}
            check(f"{tag}: a question for the owner, class (a)", rec["questions"] == 1 and q.get("1", {}).get("class") == "a", (rec, q))
        else:
            check(f"{tag}: dropped, never reviewed or asked", rec["questions"] == 0 and "the target #2 is " + tname in json.dumps(rec["dropped"]), rec["dropped"])
# the control: the same fold into an ordinary target is applied
gh, rec, r = go([issue(1, body=SUB), issue(2, body=SUB)], line(issue=1, action="FOLD-LEFTOVER", target=2, new_text=SUB + "- [ ] FOLDED TEXT\n", rule=2, evidence=[{"type": "issue", "ref": 2}]))
check("a fold into an ordinary target is applied", "FOLDED TEXT" in gh.issues[2]["body"] and gh.issues[1]["state"] == "CLOSED", rec)
# apply re-checks the target live: a target that started running (or became the owner's) after the review is not rewritten
import groom_apply as GA
for tname, kw in TGT.items():
    t0 = issue(2, **{"body": SUB, **kw}); gh = FakeGH([issue(1, body=SUB), t0])
    ctx = {"issues": {1: issue(1, body=SUB), 2: issue(2, body=SUB)}, "running": set(), "open": [1, 2], "blockers": {}, "fp": lambda i: "x"}
    res = GA.apply({"issue": 1, "action": "MERGE-INTO", "target": 2, "new_text": SUB + "- [ ] X\n", "group": "ordinary"}, ctx, "run1", NOW, tempfile.mkdtemp(), gh=gh)
    check(f"apply: a {tname} target live is refused", not res["ok"] and tname in res["why"] and gh.issues[2]["body"] == t0["body"] and gh.issues[1]["state"] == "OPEN", res)

# shadow: both keys run, nothing is applied, the would-be actions are logged
runs = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1)], close1, prs=[merged_pr(5, 9)], runs=runs, mode="shadow")
check("shadow: reviewed but nothing applied", K.PROMPTS and gh.issues[1]["state"] == "OPEN" and not gh.writes() and rec["shadow"] == 1)
check("shadow: the would-be action is logged", G._jsonl(Path(runs) / "groom_runs_would.jsonl")[0]["issue"] == 1)
gh, rec, r = go([issue(1)], close1, prs=[merged_pr(5, 9)], mode="on")
lad = Path(r) / GL.STATE; GL.save(r, {"levels": {"two-key": "shadow"}})
st = G._read(Path(r) / G.STATE, {}); st["judged"] = {}; G._write(Path(r) / G.STATE, st)
gh.issues[1]["state"] = "OPEN"; gh.calls.clear()
gh3 = FakeGH([issue(4)]); K.setup(G, gh3, propose=lambda t: (True, line(issue=4, action="IMPORTANCE", importance="low"), 1), root=ROOT, runs=r)
rec = G.run("nightly", NOW + 600, r)
check("the ladder's two-key shadow applies nothing", rec["shadow"] == 1 and not gh3.writes(), rec)

# reversals, counted by script: a reopen, an undo, a NEEDED: line by a trusted author, a new issue matching a closed one
ents = [{"id": "a", "source": "groomer", "kind": "close", "issue": 1, "ts": NOW - 86400, "title": "Follow-up: tidy thing 1"},
        {"id": "b", "source": "groomer", "kind": "close", "issue": 2, "ts": NOW - 86400, "title": "Follow-up: tidy thing 2"},
        {"id": "c", "source": "groomer", "kind": "label", "issue": 3, "ts": NOW - 86400},
        {"id": "d", "source": "groomer", "kind": "close", "issue": 4, "ts": NOW - 86400, "title": "Make the lane panel show the queue length"},
        {"id": "e", "source": "groomer", "kind": "close", "issue": 5, "ts": NOW - 86400, "title": "Follow-up: tidy thing 5"},
        {"undone": "b", "ts": NOW - 3600}]
cache = {1: {**issue(1), "state": "OPEN"}, 2: {**issue(2), "state": "CLOSED"}, 3: {**issue(3, comments=[{"body": "NEEDED: the panel uses it", "createdAt": K.iso(NOW - 600), "author": "owner"}]), "state": "OPEN"},
         4: {**issue(4), "state": "CLOSED"}, 5: {**issue(5), "state": "CLOSED"}, 9: {**issue(9, title="Make the lane panel show the queue length", age=600)}}
rv = {e["id"]: how for e, how in GR.reversals(ents, cache, NOW, trusted=lambda c: c.get("author") == "owner")}
check("reversals: reopened, undone, needed line, matching new issue; a still-closed one is not", rv == {"a": "reopened", "b": "undone", "c": "needed line", "d": "matching new issue"}, rv)
cache[3]["comments"][0]["author"] = "stranger"
rv = {e["id"]: how for e, how in GR.reversals(ents, cache, NOW, trusted=lambda c: c.get("author") == "owner")}
check("a NEEDED: line by an untrusted author does not count", "c" not in rv)

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok test_groom_observer")
