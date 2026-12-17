"""#4324 the re-spend gate: proof for red, no second review of one version, stop after a pass, the 4-run ladder, the Acceptance quality gate, the one switch.
Pure functions, fake clocks, injected git / gh / stat. Never the real gh, model or owner channel. Run: python3 tools/runner/test_loop_gate.py"""
import json, os, sys, tempfile, time
RUNS = tempfile.mkdtemp(prefix="runs-test-")
os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import loop_gate as LG, hygiene_flags as HF, review_log as RL, hygiene_hooks as HH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))
NOW = 1_800_000_000
def env(v): os.environ["HYGIENE_LOOP_GATE"] = v
env("on")

# ---- 6. the one switch ----
os.environ.pop("HYGIENE_LOOP_GATE", None)
check("default is shadow", LG.mode() == "shadow", LG.mode())
for v in ("off", "shadow", "on"): env(v); check("switch " + v, LG.mode() == v)
env("bogus"); check("unknown value = off (acts as today)", LG.mode() == "off")
env("on")

# ---- 1. proof for red: a verdict with one proven and one unproven point ----
files = {("tools/runner/foo.py", 12): True, ("tools/runner/gone.py", 3): False}
exists = lambda p, l: files.get((p, l), None if l is None else False) if (p, l) in files else (False if p.endswith(".py") and l else None)
v = "VERDICT: FIX tools/runner/foo.py:12 the guard never fires; the naming is unclear and the structure could be nicer"
j = LG.judge_proof(v, exists)
check("proof: one proven, one unproven", j["proven"] == ["tools/runner/foo.py:12 the guard never fires"] and len(j["unproven"]) == 1 and "naming" in j["unproven"][0], j)
check("proof: the verdict keeps only the proven point", j["verdict"] == "VERDICT: FIX tools/runner/foo.py:12 the guard never fires", j["verdict"])
j2 = LG.judge_proof("VERDICT: FIX it is too complicated; consider renaming", exists)
check("proof: no proven point = a PASS and both points are notes", j2["verdict"] == "VERDICT: PASS" and not j2["proven"] and len(j2["unproven"]) == 2, j2)
j3 = LG.judge_proof("VERDICT: FIX test_walk_every_screen fails with 3 screens", exists)
check("proof: a failing test name is proof", j3["proven"] and not j3["unproven"], j3)
j4 = LG.judge_proof("VERDICT: FIX tools/runner/gone.py:3 calls a removed helper", exists)
check("proof: a file that is not in the PR head is no proof", not j4["proven"] and j4["verdict"] == "VERDICT: PASS", j4)
j5 = LG.judge_proof("VERDICT: FIX [1] @oren2/talents.js:40 wrong sum; [3] @oren2/talents.js:90 nit", lambda p, l: None)
check("proof: severity form with @file:line; cannot-tell counts as proof (fail-open)", len(j5["proven"]) == 2, j5)
check("proof: a bare FIX and a PASS come back unchanged", LG.judge_proof("VERDICT: FIX", exists)["verdict"] == "VERDICT: FIX" and LG.judge_proof("VERDICT: PASS", exists)["verdict"] == "VERDICT: PASS")
check("proof: a read error counts as proof", LG.proven("a/b.py:5 x", lambda p, l: 1 / 0))
check("note text lists the points", "- the naming" in LG.note_text(["the naming"]))

# ---- 2. no second review of the same version ----
class Git:
    """A fake git over a tiny graph: head names -> own diff lines; `main_only` heads are clean merges of main on the old head."""
    def __init__(self, same): self.same = same
H1, H2, H3 = "a" * 40, "b" * 40, "c" * 40
RL.record(7, H1, "opus", "medium", "review", "pass", RUNS)
RL.record(7, H3, "opus", "medium", "review", "fix", RUNS)
import review_cut as RC
orig = RC.skip_main_merge
RC.skip_main_merge = lambda pr, old, new, runs, cfg, git, main_ref: new == H2 and old == H1       # H2 = only main merged on H1
try:
    check("same head twice = one review", LG.skip_review(7, H1, RUNS, {}, None, "origin/main") == "same-head")
    check("a main-merge-only head gets no review", LG.skip_review(7, H2, RUNS, {}, None, "origin/main") == "main-merge")
    check("a head with own changes is reviewed", LG.skip_review(7, "d" * 40, RUNS, {}, None, "origin/main") == "")
    check("a FIX head is not a PASS skip", LG.skip_review(7, H3, RUNS, {}, None, "origin/main") != "same-head")
    check("a PR with no PASS: review", LG.skip_review(99, H1, RUNS, {}, None, "origin/main") == "")
finally: RC.skip_main_merge = orig
check("last pass head", LG.last_pass_head(7, RUNS) == H1)

# ---- 3 and 4. the decision: stop after a pass, then the ladder, a test per rung ----
D = LG.decide
check("not a fix: continue", D("pass", [], [], 9, False, "green", "ordinary")["action"] == "continue")
d = D("fix", ["a.py:1 x"], [], 2, True, "green", "ordinary")
check("stop after a pass: PASS on own lines + CI green = FINISH, even at run 2", d["action"] == "finish" and d["rung"] == "pass", d)
check("stop after a pass: CI pending is still FINISH", D("fix", ["a.py:1 x"], [], 2, True, "pending", "careful")["action"] == "finish")
check("a red CI is not finished by the pass rule", D("fix", ["a.py:1 x"], [], 2, True, "red", "ordinary")["action"] == "continue")
check("LG.finish_ok is the one rule", LG.finish_ok(True, "green") and not LG.finish_ok(True, "red") and not LG.finish_ok(False, "green"))
d = D("fix", [], ["the naming"], 5, False, "green", "ordinary")
check("rung: only unproven points = FINISH", d["action"] == "finish" and d["rung"] == "unproven", d)
check("under 4 runs with a proven point: today's fix round", D("fix", ["a.py:1 x"], [], 3, False, "green", "ordinary")["action"] == "continue")
d = D("fix", ["a.py:1 x"], ["nit"], 4, False, "green", "ordinary")
check("rung: one proven point after 4 runs = one last fix with that exact list", d["action"] == "last-fix" and d["points"] == ["a.py:1 x"], d)
check("the last fix is used once", D("fix", ["a.py:1 x"], [], 5, False, "green", "ordinary", last_fix_used=True)["action"] == "close")
d = D("fix", ["a.py:1 x", "b.py:2 y"], [], 4, False, "green", "ordinary")
check("rung: two proven points, ordinary factory task = closed with one line", d["action"] == "close" and d["rung"] == "ordinary", d)
for g in ("owner", "careful", "hands-off"):
    d = D("fix", ["a.py:1 x", "b.py:2 y"], [], 6, False, "green", g)
    check(f"rung: a protected task ({g}) goes to the orchestrator and is never closed", d["action"] == "escalate" and d["rung"] == "protected", d)
check("a red CI and an unproven-only verdict is not finished", D("fix", [], ["nit"], 5, False, "red", "ordinary")["action"] != "finish")
check("close text is one line with an undo", "\n" not in LG.close_text(["a.py:1 x"]) and "reopen" in LG.close_text(["a.py:1 x"]))
check("ci state", LG.ci_state([]) == "green" and LG.ci_state([], True) == "pending" and LG.ci_state(["tests"]) == "red")

# own_pass: PASS on the head itself, or on an earlier head with the same own lines
import mechsync
o1, o2 = mechsync.pr_files_unchanged, mechsync.pr_diff_unchanged
mechsync.pr_files_unchanged = lambda git, old, new, ref: new == H2
mechsync.pr_diff_unchanged = lambda git, old, new, ref: False
try:
    check("own pass: the reviewed head", LG.own_pass(7, H1, RUNS, None, "origin/main"))
    check("own pass: main merged on the reviewed head", LG.own_pass(7, H2, RUNS, None, "origin/main"))
    check("own pass: a head with new own lines has none", not LG.own_pass(7, "d" * 40, RUNS, None, "origin/main"))
finally: mechsync.pr_files_unchanged, mechsync.pr_diff_unchanged = o1, o2

# the runner's review-start hook and its helpers
RC.skip_main_merge = lambda pr, old, new, runs, cfg, git, main_ref: new == H2 and old == H1
r7 = tempfile.mkdtemp(prefix="runs-skip-"); RL.record(7, H1, "opus", "medium", "review", "pass", r7); built = []
mk_git = lambda: built.append(1) or (lambda a: (0, ""))
st7 = []; stat7 = lambda ev, **kw: st7.append((ev, kw))
try:
    import mechsync as MS; _o1, _o2 = MS.pr_files_unchanged, MS.pr_diff_unchanged
    MS.pr_files_unchanged = lambda git, old, new, main_ref: old == H1 and new == H2; MS.pr_diff_unchanged = lambda *a: False
    try: env("shadow"); check("skip hook, shadow: reviews as today, logs the would-skip", LG.skip_hook(7, 7, H2, r7, {}, mk_git, "origin/main", stat7, NOW) == "" and "would-stop" in (Path(r7) / LG.LOG).read_text() and not st7)
    finally: MS.pr_files_unchanged, MS.pr_diff_unchanged = _o1, _o2
    check("skip hook, shadow: reads only, no carried PASS row is written", not RL.opus_pass(7, H2, r7) and not any(r.get("kind") == "carry" for r in RL.rows(r7)), RL.rows(r7))
    env("on"); check("skip hook, on: a main-merge-only head is not reviewed", LG.skip_hook(7, 7, H2, r7, {}, mk_git, "origin/main", stat7, NOW) == "main-merge" and st7 and st7[0][0] == "loop_stop")
    n0 = len(built); check("skip hook: a same-head PASS asks no git question (review_cut skips it)", LG.skip_hook(7, 7, H1, r7, {}, mk_git, "origin/main", stat7, NOW) == "" and len(built) == n0)
    check("skip hook: a head with own changes is reviewed", LG.skip_hook(7, 7, "d" * 40, r7, {}, mk_git, "origin/main", stat7, NOW) == "")
    env("off"); check("skip hook, off: reviews as today", LG.skip_hook(7, 7, H2, r7, {}, mk_git, "origin/main", stat7, NOW) == "")
    RC.skip_main_merge = lambda pr, old, new, runs, cfg, git, main_ref: git(["x"]) and True
    env("on"); check("skip hook: a git factory that raises = review as today", LG.skip_hook(7, 7, H2, r7, {}, lambda: 1 / 0, "origin/main", stat7, NOW) == "")
finally: RC.skip_main_merge = orig
tree = {"a.py": "1\n2\n3\n"}
def fgit(a):
    if a[:2] == ["cat-file", "-e"]: return (0, "") if a[2].startswith("HEAD") else (1, "")
    if a[0] == "show": return (0, tree[a[1].split(":", 1)[1]]) if a[1].split(":", 1)[1] in tree else (128, "")
    return (1, "")
ex = LG.exists_in_head(fgit, "HEAD1")
check("exists in head: file and line", ex("a.py", 3) is True and ex("a.py", 4) is False and ex("zz.py", 1) is False and ex("a.py", None) is True)
check("exists in head: an unreadable head = cannot tell", LG.exists_in_head(fgit, "nope")("a.py", 1) is None)
r8 = tempfile.mkdtemp(prefix="runs-lf-")
(Path(r8) / LG.STATE).write_text("[1, 2]"); check("a state file that is not a dict: the last fix counts as unused (fail-open, no raise)", LG.last_fix_used(5, r8) is False)
os.remove(Path(r8) / LG.STATE)
check("the last fix is taken once", not LG.last_fix_used(5, r8) and (LG.mark_last_fix(5, r8) or True) and LG.last_fix_used(5, r8) and not LG.last_fix_used(6, r8))

# ---- the gate row: covered for the merge gate, no model PASS (#4324) ----
r9 = tempfile.mkdtemp(prefix="runs-gate-"); RL.record(30, H1, "opus", "high", "review", "fix", r9)
check("a FIX head is not covered", not RL.head_covered(30, H1, r9) and not RL.head_covered(30, H2, r9))
check("record_gate writes one row", LG.record_gate(30, H2, 5, r9) is True)
check("the gate row covers the head for the merge gate", RL.head_covered(30, H2, r9))
check("the gate row is no Opus PASS, no head PASS, no last PASS head (the approver looks first, a later review is not skipped)",
      not RL.opus_pass(30, H2, r9) and RL.pass_on_head(30, H2, r9) == "" and LG.last_pass_head(30, r9) == "" and not RL.had_pass(30, r9))
check("record_gate never raises", LG.record_gate(None, None, None, "/proc/nope/x") in (True, False))
_jn = lambda d: "".join(f.read_text(encoding="utf-8", errors="replace") for f in Path(d).rglob("*") if f.is_file() and f.name != "review_log.jsonl")
check("the review row is a review_done journal event, the gate row is none (no finished review shown)", _jn(r9).count("review_done") == 1, _jn(r9).count("review_done"))

# ---- the escalation text is the ladder's own ----
et = LG.escalation_text(5, ["a.py:1 x"], 4, ["VERDICT: FIX a.py:1 x"])
check("escalation text: model runs, the points, the orchestrator; not 'fix rounds'", "4 model runs" in et and "a.py:1 x" in et and "orchestrator" in et and "fix rounds" not in et and "still RED" not in et, et)

# ---- the hook after a review verdict (after_review) ----
def ads(runs_done=2, own=False, red=(), last=False):
    rec = {"stat": [], "comment": []}
    return {"runs_done": lambda: runs_done, "own_pass": lambda: own, "red_checks": lambda: list(red), "exists": lambda p, l: True if p.endswith(".py") else False,
            "comment": rec["comment"].append, "stat": lambda ev, **kw: rec["stat"].append((ev, kw)), "last_fix_used": last}, rec
VM = "VERDICT: FIX tools/runner/foo.py:12 the guard never fires; the naming is unclear"
r6 = tempfile.mkdtemp(prefix="runs-hook-")
env("shadow"); a, rec = ads()
check("shadow: today's path, but the would-be is logged", LG.after_review(5, 50, VM, "body", "ordinary", a, r6, NOW) is None and "would-stop" in (Path(r6) / LG.LOG).read_text() and not rec["comment"] and not rec["stat"])
env("off"); check("off: today's path, nothing logged", LG.after_review(5, 50, VM, "body", "ordinary", ads()[0], tempfile.mkdtemp(), NOW) is None)
env("on"); a, rec = ads()
h = LG.after_review(5, 50, VM, "full review", "ordinary", a, r6, NOW)
check("hook: one proven + one unproven point = a fix round with only the proven one", h and h["action"] == "reduced" and h["verdict"] == "VERDICT: FIX tools/runner/foo.py:12 the guard never fires" and "the naming" not in h["verdict"] and "full review" in h["rv"] and "notes, do not fix" in h["rv"], h)
check("hook: the unproven point is logged on the PR as a note, a stat event is written", len(rec["comment"]) == 1 and "the naming" in rec["comment"][0] and rec["stat"][0][0] == "loop_stop" and rec["stat"][0][1]["rung"] == "proof", rec)
a, rec = ads(); h = LG.after_review(5, 50, "VERDICT: FIX it is complicated; rename things", "b", "ordinary", a, r6, NOW)
check("hook: only unproven points = a PASS (merge path), points are notes, no fix round", h["action"] == "finish" and h["verdict"] == "VERDICT: PASS" and len(rec["comment"]) == 1 and "rename things" in rec["comment"][0], h)
a, rec = ads(own=True); h = LG.after_review(5, 50, VM, "b", "ordinary", a, r6, NOW)
check("hook: stop after a pass: PASS on own lines + green CI = FINISH and every open point is a note", h["action"] == "finish" and h["verdict"] == "VERDICT: PASS" and "foo.py:12" in rec["comment"][0] and "the naming" in rec["comment"][0], h)
a, rec = ads(own=True, red=["tests"]); h = LG.after_review(5, 50, VM, "b", "ordinary", a, r6, NOW)
check("hook: a red CI is not finished by a pass", h and h["action"] == "reduced", h)
a, rec = ads(runs_done=4); h = LG.after_review(5, 50, "VERDICT: FIX tools/runner/foo.py:12 the guard never fires", "b", "ordinary", a, r6, NOW)
check("hook: ladder, one proven point after 4 runs = one last fix with that exact list", h["action"] == "last-fix" and h["verdict"] == "VERDICT: FIX tools/runner/foo.py:12 the guard never fires" and h["points"] == ["tools/runner/foo.py:12 the guard never fires"], h)
two = "VERDICT: FIX tools/runner/foo.py:12 one; tools/runner/bar.py:3 two"
a, rec = ads(runs_done=4); h = LG.after_review(5, 50, two, "b", "ordinary", a, r6, NOW)
check("hook: ladder, more blocking after 4 runs on an ordinary task = close", h["action"] == "close" and rec["stat"][-1][1]["rung"] == "ordinary", h)
a, rec = ads(runs_done=5); h = LG.after_review(5, 50, two, "b", "careful", a, r6, NOW)
check("hook: a protected task is escalated, never closed", h["action"] == "escalate", h)
a, rec = ads(runs_done=5, last=True); h = LG.after_review(5, 50, "VERDICT: FIX tools/runner/foo.py:12 x", "b", "ordinary", a, r6, NOW)
check("hook: the last fix is not repeated", h["action"] == "close", h)
check("hook: a pre-check bounce, a PASS and a bare FIX are left alone", all(LG.after_review(5, 50, v, "b", "ordinary", ads(runs_done=9)[0], r6, NOW) is None for v in ("VERDICT: FIX pre-check (no review was started): tests red", "VERDICT: PASS", "VERDICT: FIX")))
bad = ads()[0]; bad["runs_done"] = lambda: 1 / 0
check("the header is one line plus the verdict (one newline, no replace)", LG.HEADER.endswith("them.\n") and "\n\n" not in LG.HEADER)
a, rec = ads(runs_done=4); h = LG.after_review(5, 50, "VERDICT: FIX tools/runner/foo.py:12 the guard never fires", "RV", "ordinary", a, r6, NOW)
check("hook: the fix prompt starts with the header, the verdict, a blank line, the review", h["rv"] == LG.HEADER + h["verdict"] + "\n\nRV", h["rv"])
check("hook: any error = today's path (fail-open)", LG.after_review(5, 50, VM, "b", "ordinary", bad, r6, NOW) is None)
env("on")

# ---- 5. the Acceptance quality gate ----
good = "## Acceptance\n- [ ] `tools/runner/x.py` prints the count\n- [ ] test_x.py fails with the list\n\nOut of scope: y\n"
vague = "## Acceptance\n- [ ] it feels better\n- [ ] the code is clean\n"
many = "## Acceptance\n" + "".join(f"- [ ] `x.py` does thing {i}\n" for i in range(9))
check("quality: checkable points pass", LG.acceptance_quality(good) == (True, ""))
ok, why = LG.acceptance_quality(vague); check("quality: no checkable line", not ok and "checkable" in why, why)
ok, why = LG.acceptance_quality(many); check("quality: more than 8 points", not ok and "9" in why, why)
check("quality: exactly 8 is fine", LG.acceptance_quality("## Acceptance\n" + "".join(f"- [ ] `x.py` does {i}\n" for i in range(8)))[0])
check("quality: no section is not judged here", LG.acceptance_quality("just words") == (True, ""))
check("points stop at Out of scope", len(LG.acceptance_points(good)) == 2)
check("a wrapped line joins its point", LG.acceptance_points("## Acceptance\n- [ ] a\n  b `c.py`\n") == ["a b `c.py`"])

def mk(n, body, labels=("ready-for-agent", "pack")): return {"number": n, "title": "t", "body": body, "labels": list(labels)}
LIVE = {}                                                                                  # the live read: number -> {body, state_reason}
def closed(*pairs, reason="completed"):
    """The cache's closed rows (number only, NO body key, as ghcache's closed query) + their live state."""
    for n, body in pairs: LIVE[n] = {"body": body, "state_reason": reason}
    return [{"number": n, "title": "t", "state": "CLOSED"} for n, _ in pairs]
fetch = lambda n: LIVE.get(n)
asked, stats = [], []
ask = lambda t: asked.append(t); st = lambda n, ev, **kw: stats.append((n, ev, kw))
r2 = tempfile.mkdtemp(prefix="runs-acc-")
T0 = NOW
env("shadow")
check("shadow: never holds", LG.acceptance_gate(mk(1, vague), "ordinary", T0, r2, ask, st) is False)
check("shadow: logs the would-hold once, asks nobody", len(stats) == 1 and stats[0][1] == "loop_hold" and not asked, (stats, asked))
check("shadow again: no second stat for the same text", LG.acceptance_gate(mk(1, vague), "ordinary", T0 + 60, r2, ask, st) is False and len(stats) == 1)
env("on")
check("on, but nothing judged yet: no evidence, no hold", LG.acceptance_gate(mk(1, vague), "ordinary", T0 + 8 * 86400, r2, ask, st) is False and not asked)
LG.acceptance_tick(T0 + 8 * 86400, closed((1, good)), fetch, r2)                                     # #1 was rewritten: its would-hold was right (the first evidence)
check("on but the shadow log is under 7 days: still no hold", LG.acceptance_gate(mk(1, vague), "ordinary", T0 + 3 * 86400, r2, ask, st) is False and not asked)
T1 = T0 + 8 * 86400
check("on after 7 days: the vague task is held", LG.acceptance_gate(mk(2, vague), "ordinary", T1, r2, ask, st) is True)
check("it goes to the inbox once", len(asked) == 1 and "#2" in asked[0], asked)
check("held again: no second inbox line", LG.acceptance_gate(mk(2, vague), "ordinary", T1 + 600, r2, ask, st) is True and len(asked) == 1)
check("no way to ask (no inbox): never held, never marked asked (nobody would see the line)", LG.acceptance_gate(mk(6, vague), "ordinary", T1, r2, None, st) is False and not LG._read(Path(r2) / LG.STATE, {})["would"]["6"]["asked"])
check("the inbox comes back: the task is asked and held", LG.acceptance_gate(mk(6, vague), "ordinary", T1 + 60, r2, ask, st) is True and len(asked) == 2 and "#6" in asked[1], asked)
check("a rewrite ends the hold", LG.acceptance_gate(mk(2, good), "ordinary", T1 + 900, r2, ask, st) is False)
check("the hold ends by itself after a day", LG.acceptance_gate(mk(2, vague), "ordinary", T1 + 2 * 86400, r2, ask, st) is False)
check("a protected task is never held", LG.acceptance_gate(mk(3, vague), "careful", T1, r2, ask, st) is False and LG.acceptance_gate(mk(3, vague), "owner", T1, r2, ask, st) is False)
check("P0 / bug / express are exempt", all(LG.acceptance_gate(mk(4, vague, ("ready-for-agent", l)), "ordinary", T1, r2, ask, st) is False for l in ("P0", "bug", "express")))
env("off"); check("off: never holds", LG.acceptance_gate(mk(5, vague), "ordinary", T1, r2, ask, st) is False)
env("on")
# the 1 in 10 rule: would-holds that were built and merged with no rewrite count as wrongly held
r3 = tempfile.mkdtemp(prefix="runs-acc3-")
for k in range(10): LG.acceptance_gate(mk(100 + k, vague), "ordinary", T0, r3, ask, st)       # shadow window opens at T0 (mode on, but too early to act)
LG.acceptance_tick(T1, closed(*[(100 + k, vague) for k in range(3)]), fetch, r3)                        # 3 of 10 merged unchanged = 30 % wrong
check("over 1 in 10 wrongly held: the gate stays shadow", LG.acceptance_gate(mk(200, vague), "ordinary", T1, r3, ask, st) is False)
r4 = tempfile.mkdtemp(prefix="runs-acc4-")
for k in range(12): LG.acceptance_gate(mk(300 + k, vague), "ordinary", T0, r4, ask, st)
LG.acceptance_tick(T1, closed((300, vague), (301, good)), fetch, r4)                              # 1 of 2 judged is wrong...
LG.acceptance_tick(T1, closed(*[(300 + k, good) for k in range(2, 12)]), fetch, r4)                    # ...and 10 rewritten = 1 of 12 wrong (8 %)
check("under 1 in 10 wrongly held: the gate acts", LG.acceptance_gate(mk(400, vague), "ordinary", T1, r4, ask, st) is True)
LG.acceptance_tick(T1, None, fetch, r4)                                                  # a bad input never raises
# the closed rows of the cache have no body: the judgement reads the body + state reason live, and only a COMPLETED close is evidence
r6 = tempfile.mkdtemp(prefix="runs-acc6-")
for k in range(3): LG.acceptance_gate(mk(500 + k, vague), "ordinary", T0, r6, ask, st)
LG.acceptance_tick(T1, [{"number": 500}], lambda n: None, r6)                             # the live read failed: not judged (tried again next tick)
w6 = lambda: LG._read(Path(r6) / LG.STATE, {})["would"]
check("a closed row without a body is never judged from the cache", w6()["500"]["wrong"] is None and not w6()["500"].get("skip"), w6()["500"])
LG.acceptance_tick(T1, closed((500, vague)), fetch, r6)
check("a completed close with the same text (read live) is wrongly held", w6()["500"]["wrong"] is True, w6()["500"])
LG.acceptance_tick(T1, closed((501, vague), reason="not_planned"), fetch, r6)
check("a not-planned close is no evidence: skipped, never judged", w6()["501"]["wrong"] is None and w6()["501"]["skip"] == "not_planned", w6()["501"])
calls6 = []
LG.acceptance_tick(T1, [{"number": 500}, {"number": 501}], lambda n: calls6.append(n), r6)
check("a judged or skipped close is not read again", calls6 == [], calls6)
check("acceptance-ok is no exemption (not in the spec)", LG.acceptance_gate(mk(502, vague, ("ready-for-agent", "acceptance-ok")), "ordinary", T0 + 60, r6, ask, st) is False and "502" in w6())
check("a broken state file never raises", (Path(r4) / LG.STATE).write_text("{bad", encoding="utf-8") is not None and LG.acceptance_gate(mk(401, vague), "ordinary", T1, r4, ask, st) is False)

# ---- stats and the HYGIENE line ----
r5 = tempfile.mkdtemp(prefix="runs-note-")
check("no events: no note", LG.note(NOW, r5) == "")
env("shadow")
LG.log("would-stop", 7, r5, NOW - 60, rung="pass"); LG.log("would-stop", 8, r5, NOW - 60, rung="unproven"); LG.log("acceptance-would", 9, r5, NOW - 60, why="x"); LG.log("would-stop", 8, r5, NOW - 3 * 86400, rung="pass")
n = LG.note(NOW, r5)
check("the note counts the stops and the holds of the last day", "loop gate shadow: 2 stops" in n and "pass 1" in n and "unproven 1" in n and "1 acceptance holds" in n, n)
check("the HYGIENE note of hygiene_hooks carries the loop gate part", "loop gate" in (HH.note(NOW, Path(r5)) or ""), HH.note(NOW, Path(r5)))
check("a log write to a missing folder never raises", LG.log("stop", 1, "/proc/none/x", NOW) is None)
os.environ.pop("HYGIENE_LOOP_GATE", None)

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
