"""#4345 part 3D (design 4.5, 4.10, 16 part 3D, as changed by D4 and the weekly limit): the owner's four classes and his one question. Test chat only:
the summary sender is a fake (OREN_TEST); the real owner is never asked. Run: python3 tools/runner/test_owner_classes.py"""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, owner_classes as OC, groom_ladder as GL, hygiene_log as HL, hygiene_summary as HS, groom_fake as K
G.CHECKED_MIN = 0                                   # #4715: gate open here; tested in test_groom.py
from groom_fake import NOW, issue, FakeGH, line, merged_pr

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

ROOT = Path(tempfile.mkdtemp(prefix="groom-root-"))
OWN = ("owner-order", "pack", "P2")
def go(issues, decisions, prs=(), runs=None, review=None):
    gh = FakeGH(issues); K.flags(groom="on")
    r = K.setup(G, gh, prs=prs, propose=lambda t: (True, decisions, 10), review=review, root=ROOT, runs=runs)
    return gh, G.run("nightly", NOW, r), r

# the four classes, decided by script
check("class a: proven done or duplicate", OC.klass("owner", "CLOSE") == "a" and OC.klass("owner", "MERGE-INTO") == "a")
check("class b: unclear or too big", OC.klass("owner", "REWRITE") == "b" and OC.klass("owner", "SPLIT") == "b")
check("class c: doubtful", OC.klass("owner", "DOUBT") == "c" and OC.klass("owner", "SHELF") == "c")
check("class d: protected", OC.klass("protected", "CLOSE") == "d")
check("D4: a game task's close is his too", OC.klass("game", "CLOSE") == "a")
check("a factory task has no class", OC.klass("ordinary", "CLOSE") == "")

# (a) D4: his task proven done is never closed by the groomer: it becomes a question with the proof; no answer = keep
runs = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1, labels=OWN)], line(issue=1, action="CLOSE", rule=1, reason="the PR covers all points", evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)], runs=runs)
check("(a) not closed, one question queued", gh.issues[1]["state"] == "OPEN" and not gh.writes() and rec["questions"] == 1, rec)
q = OC.question_for_today(NOW, runs)
check("(a) the question carries the proof and the recommendation close", q and "#1" in q["text"] and "the PR covers all points" in q["text"] and "ההמלצה: לסגור" in q["text"], q)
check("the question is in Hebrew with drop/keep answers", "drop 1" in q["text"] and "keep 1" in q["text"] and "בלי תשובה: נשארת" in q["text"])
OC.unanswered_keep(NOW + 4 * 86400, runs)
check("no answer in 3 days = keep (rule 22)", (OC.load(runs)["asked"]["1"]["answer"] or "").startswith("keep") and "1" in (G._read(Path(runs) / G.STATE, {}).get("kept") or {}))
# a reviewer reject of his question: not even asked
runs2 = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1, labels=OWN)], line(issue=1, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)], runs=runs2, review=K.reject_all)
check("a question goes to him only after both keys agree", rec["questions"] == 0 and OC.question_for_today(NOW, runs2) is None)

# (b) rewritten or split after both keys, his words kept in full under "Owner's words"; every part keeps his label and priority
body = "## Acceptance\n- [ ] the board shows the queue (test_board.py)\n- [ ] the board shows the lanes (test_board.py)\n"
gh, rec, r = go([issue(1, labels=OWN, body=body)], line(issue=1, action="REWRITE", new_text="## Acceptance\n- [ ] the board shows the queue (test_board.py): count\n- [ ] the board shows the lanes (test_board.py)\n"))
check("(b) rewrite applied with his words kept in full", "## Owner's words" in gh.issues[1]["body"] and body.strip() in gh.issues[1]["body"], gh.issues[1]["body"])
K.FILED.clear()
gh, rec, r = go([issue(1, labels=OWN, body=body)], line(issue=1, action="SPLIT", children=[{"title": "queue", "body": "- [ ] the board shows the queue (test_board.py)"}, {"title": "lanes", "body": "- [ ] the board shows the lanes (test_board.py)"}]))
check("(b) split: every part keeps his label and priority", len(K.FILED) == 2 and all("owner-order" in l and "P2" in l for _, _, l in K.FILED), K.FILED)
check("(b) split parts carry his words", all("Owner's words" in b for _, b, _ in K.FILED))
runs3 = tempfile.mkdtemp(prefix="groom-runs-")
many = [issue(10 + k, labels=OWN, body=f"## Acceptance\n- [ ] point {k} (t.py)\n") for k in range(7)]
gh, rec, r = go(many, "\n".join(line(issue=10 + k, action="REWRITE", new_text=f"## Acceptance\n- [ ] point {k} (t.py): clearer\n") for k in range(7)), runs=runs3)
check("(b) at most 5 a day", rec["applied"] == 5 and sum("class (b)" in d["why"] or "5 class" in d["why"] for d in rec["dropped"]) == 2, rec)

# (c) doubtful: nothing changes; it may become a question
gh, rec, r = go([issue(1, labels=OWN)], line(issue=1, action="DOUBT", reason="it fights the newer order on the board"))
check("(c) doubt: nothing changes, one question", not gh.writes() and rec["questions"] == 1)
gh, rec, r = go([issue(1, labels=OWN)], line(issue=1, action="HOLD", target=2) + "\n" + line(issue=1, action="PRIORITY", priority="P3", reason="r"))
check("(c) his task is never held or lowered", not gh.writes() and len(rec["dropped"]) == 2, rec["dropped"])

# (d) protected: never closed, rewritten, split, merged, held, re-ordered or asked about
prot = issue(1, labels=OWN, body="## Acceptance\n- [ ] the payment card limit is checked\n")
for a in ("CLOSE", "REWRITE", "SPLIT", "MERGE-INTO", "HOLD", "PRIORITY", "SHELF", "DOUBT"):
    gh, rec, r = go([prot, issue(2)], line(issue=1, action=a, rule=1, target=2, priority="P1", new_text="x", children=[{"title": "a"}, {"title": "b"}], evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)])
    check(f"(d) protected: no {a}, no question", not gh.writes() and rec["questions"] == 0 and gh.issues[1]["body"] == prot["body"], (a, rec))

# questions: at most 1 a day AND at most 5 a week; the costliest first; never asked twice; the summary says how many wait
runs = Path(tempfile.mkdtemp(prefix="groom-runs-"))
props = [{"issue": 100 + k, "action": "DOUBT" if k < 6 else "CLOSE", "group": "owner", "reason": "r", "evidence": [], "fp": "f", "title": f"t{k}"} for k in range(8)]
OC.queue_questions(props, NOW, runs)
asked, mores = [], []
monday = NOW + 3 * 86400                                   # Friday 15 Jan + 3 = Monday 18 Jan 2027
for d in range(7):
    t = monday + d * 86400
    q1 = OC.question_for_today(t, runs); q2 = OC.question_for_today(t + 3600, runs)
    check(f"day {d}: the same one question all day", q1 == q2)
    if q1: asked.append(q1["issue"]); mores.append(q1["more"])
check("at most 5 a week (Monday to Sunday)", len(asked) == 5, asked)
check("the costliest first (closes before doubts)", asked[:2] == [106, 107], asked)
check("never asked twice", len(set(asked)) == len(asked))
check("the summary says how many wait", mores[:2] == [7, 6], mores)
q = OC.question_for_today(monday + 7 * 86400, runs)
check("a new week asks again", q and q["issue"] not in asked)
OC.queue_questions([props[6]], NOW, runs)
check("a task asked once is never queued again", "106" not in (OC.load(runs).get("waiting") or {}))

# the weekly line: one short line on Saturday only
sat = NOW + 86400
check("weekly line on Saturday", OC.weekly_line(sat, runs, {"not_needed": 4}).startswith("שבועי") and "4" in OC.weekly_line(sat, runs, {"not_needed": 4}))
check("no weekly line on another day", OC.weekly_line(NOW, runs) == "")

# the daily summary carries the one question (test chat only: the sender is a fake, never the owner's channel)
sent = []; rq = Path(tempfile.mkdtemp(prefix="groom-runs-"))
OC.queue_questions([{"issue": 42, "action": "CLOSE", "group": "owner", "reason": "done by the merged PR", "evidence": [], "fp": "f", "title": "the board"}], NOW, rq)
ok, lines = HS.send_summary(NOW, rq, entries=[], board={"open": 3}, waste={}, question=lambda: OC.question_for_today(NOW, rq), send=lambda t: sent.append(t) or True,
                            weekly=lambda: OC.weekly_line(NOW + 86400, rq, {"not_needed": 2}))
check("the summary (test chat) carries the one question and the weekly line", ok and sent and "שאלה אחת" in sent[0] and "drop 42" in sent[0] and "שבועי" in sent[0], sent)
src = (HERE / "hygiene_summary.py").read_text(encoding="utf-8")
check("the summary takes the question and the weekly line", "weekly" in src and "question" in src)
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
check("the watchdog passes the groomer's question and weekly line to the summary", "owner_classes.question_for_today" in wd and "owner_classes.weekly_line" in wd)

# his replies: undo <summary line>, drop <issue> (only if asked), keep <issue>
runs = Path(tempfile.mkdtemp(prefix="groom-runs-")); gh = FakeGH([issue(1, labels=OWN), issue(2), issue(3)])
K.setup(G, gh, root=ROOT, runs=runs)
OC.queue_questions([{"issue": 1, "action": "CLOSE", "group": "owner", "reason": "done", "evidence": [], "fp": "f1", "title": "t"}], NOW, runs)
OC.question_for_today(NOW, runs)
check("drop of a task he was not asked about closes nothing", "not asked" in OC.reply("drop 2", runs, NOW, gh) and gh.issues[2]["state"] == "OPEN")
res = OC.reply("drop 1", runs, NOW, gh)
check("drop <issue>: closed on his answer, logged", gh.issues[1]["state"] == "CLOSED" and "closed" in res and any(e.get("issue") == 1 for e in HL.read(0, runs / HL.NAME)), res)
check("drop twice: answered once", "already answered" in OC.reply("drop 1", runs, NOW, gh))
OC.queue_questions([{"issue": 3, "action": "DOUBT", "group": "owner", "reason": "x", "evidence": [], "fp": "f3", "title": "t3"}], NOW, runs)
OC.question_for_today(NOW + 86400, runs)
check("keep <issue>: kept on its facts (rule 22)", "kept" in OC.reply("keep 3", runs, NOW, gh) and (G._read(runs / G.STATE, {}).get("kept") or {}).get("3") == "f3")
check("anything else is not understood", "not understood" in OC.reply("please close everything", runs, NOW, gh))
# undo <n>: the summary line n is undone exactly
gh, rec, r = go([issue(5), issue(6)], line(issue=5, action="PRIORITY", priority="P1", reason="r") + "\n" + line(issue=6, action="IMPORTANCE", importance="low", reason="r"))
HS.send_summary(NOW + 60, Path(r), board={}, waste={}, send=lambda t: sent.append(t) or True, path=Path(r) / HL.NAME)
e1 = HS.undo_for(1, runs=Path(r), path=Path(r) / HL.NAME)
check("the summary numbers the groomer's actions", e1 and e1.get("source") == "groomer", e1)
res = OC.reply(f"undo 1", Path(r), NOW + 120, gh)
check("undo <n>: that summary line is undone exactly", (sorted(gh.issues[5]["labels"]) == sorted(issue(5)["labels"]) if e1["issue"] == 5 else not any(l.startswith(G.IMP) for l in gh.issues[6]["labels"])), (res, gh.issues[5], gh.issues[6]))
check("undo <n>: the task is immune and kept", e1["issue"] in HL.immune(Path(r) / HL.NAME) and str(e1["issue"]) in (G._read(Path(r) / G.STATE, {}).get("kept") or {}))

# two owner undos of class (a) or (b) in 7 days: both classes to shadow for 7 days
runs = Path(tempfile.mkdtemp(prefix="groom-runs-"))
st = {"owner_undos": [{"ts": NOW - 86400, "issue": 1, "owner_task": True}, {"ts": NOW - 3600, "issue": 2, "owner_task": True}]}; OC.save(runs, st)
check("two owner undos: (a) and (b) to shadow", OC.ab_check(NOW, runs) and OC.ab_shadow(NOW + 86400, runs) and not OC.ab_shadow(NOW + 8 * 86400, runs))
gh, rec, r = go([issue(1, labels=OWN, body=body)], line(issue=1, action="REWRITE", new_text=body + "- [ ] clearer\n"), runs=runs)
check("in (b) shadow a rewrite of his task is not applied", not gh.writes() and rec["shadow"] == 1, rec)

# a protected hit: every close and merge off at once + ONE alarm, until resumed
runs = Path(tempfile.mkdtemp(prefix="groom-runs-")); K.ALARMS.clear()
ents = [{"id": "x", "source": "groomer", "kind": "close", "issue": 9, "ts": NOW, "undo": {"group": "protected"}}]
OC.protected_hit(ents, {}, NOW, runs, lambda s, t: K.ALARMS.append((s, t))); OC.protected_hit(ents, {}, NOW + 60, runs, lambda s, t: K.ALARMS.append((s, t)))
check("protected hit: closes off + ONE alarm", GL.closes_off(GL.load(runs), NOW + 86400 * 30) and [s for s, _ in K.ALARMS] == ["groom-protected"])
gh, rec, r = go([issue(1)], line(issue=1, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)], runs=runs)
check("protected hit: nothing is closed after it", gh.issues[1]["state"] == "OPEN")
GL.resume(runs)
check("resume brings closes back", not GL.closes_off(GL.load(runs), NOW))

# ---- #5656: with the self-managed switch on (#5487) a proven close of an owner or game task is the agents' decision ----
import owner_auto
off_switch, owner_auto.self_managed = owner_auto.self_managed, lambda home=None: True
done = lambda n: line(issue=n, action="CLOSE", rule=1, reason="the PR covers all points", evidence=[{"type": "pr", "ref": 5}])
GAME_L = (sorted(G.GAME)[0], "pack", "P2")
for name, labs in (("owner", OWN), ("game", GAME_L), ("owner-game", ("owner-order",) + GAME_L)):
    runs = tempfile.mkdtemp(prefix="groom-runs-")
    gh, rec, r = go([issue(1, labels=labs)], done(1), prs=[merged_pr(5, 9)], runs=runs)
    check(f"on: {name} task proven done is closed, not asked", gh.issues[1]["state"] == "CLOSED" and rec["applied"] == 1 and rec["questions"] == 0 and OC.question_for_today(NOW, runs) is None, rec)
    out = []
    HS.send_summary(NOW + 60, Path(r), board={}, waste={}, send=lambda t: out.append(t) or True, path=Path(r) / HL.NAME)
    check(f"on: {name} close is in the daily summary with its undo number", out and "undo 1" in out[0] and "במשימה שלך" in out[0] and "#1" in out[0], out)
    check(f"on: {name} undo reopens it", "undone" in OC.reply("undo 1", Path(r), NOW + 120, gh) and gh.issues[1]["state"] == "OPEN")
gh, rec, r = go([issue(1, title="same thing"), issue(2, title="same thing", labels=OWN)], "")
check("on: an owner twin (a duplicate) is closed", gh.issues[2]["state"] == "CLOSED" and rec["questions"] == 0, rec)
# doubtful: stays open, asks nothing
for a, kw in (("DOUBT", {}), ("SHELF", {"rule": 13}), ("CLOSE", {"rule": 3, "evidence": [{"type": "pr", "ref": 5}]})):
    for labs in (OWN, GAME_L):
        runs = tempfile.mkdtemp(prefix="groom-runs-")
        gh, rec, r = go([issue(1, labels=labs)], line(issue=1, action=a, **kw), prs=[merged_pr(5, 9)], runs=runs)
        check(f"on: doubtful {a} {labs[0]}: stays open, no question", not gh.writes() and rec["questions"] == 0 and OC.question_for_today(NOW, runs) is None, rec)
runs = Path(tempfile.mkdtemp(prefix="groom-runs-"))
OC.save(runs, {"waiting": {"7": {"ts": NOW, "issue": 7, "action": "DOUBT", "class": "c", "cost": 1}}})
check("on: a question queued before the switch is not asked", OC.question_for_today(NOW, runs) is None and not OC.load(runs).get("asked"))
check("on: the weekly line speaks of no questions", "שאלות" not in OC.weekly_line(NOW + 86400, runs, {}) and OC.weekly_line(NOW + 86400, runs, {}).startswith("שבועי"))
# a split of his task: the parts carry every point, so the parent is closed without a question
K.FILED.clear(); runs = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r = go([issue(1, labels=OWN, body=body)], line(issue=1, action="SPLIT", children=[{"title": "queue", "body": "- [ ] the board shows the queue (test_board.py)"}, {"title": "lanes", "body": "- [ ] the board shows the lanes (test_board.py)"}]), runs=runs)
check("on: split of his task closes the parent, no question", gh.issues[1]["state"] == "CLOSED" and OC.question_for_today(NOW, runs) is None, (rec, gh.issues[1]))
# unchanged with the switch on: protected, running, shadow / off, two undos
for p_ in (prot, issue(1, labels=OWN + ("in-progress",))):
    gh, rec, r = go([p_], done(1), prs=[merged_pr(5, 9)])
    check("on: protected and running tasks are never touched", not gh.writes() and rec["questions"] == 0, rec)
for mode_ in ("shadow", "off"):
    gh = FakeGH([issue(1, labels=OWN)]); K.flags(groom=mode_)
    r = K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, done(1), 10), root=ROOT)
    rec = G.run("nightly", NOW, r)
    check(f"on: groomer {mode_} still applies", not gh.writes() and OC.question_for_today(NOW, r) is None, rec)
runs = tempfile.mkdtemp(prefix="groom-runs-"); OC.save(runs, {"ab_shadow_until": NOW + 86400})
gh, rec, r = go([issue(1, labels=OWN)], done(1), prs=[merged_pr(5, 9)], runs=runs)
check("on: after two undos the closes of his tasks are shadow", not gh.writes() and rec["shadow"] == 1 and rec["questions"] == 0, rec)
owner_auto.self_managed = off_switch

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok test_owner_classes")
