"""#282 parked issues: batch members, manual/later, polish lists, night report. Run: python3 tools/runner/test_parked.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import calendar, json, sys
sys.argv.append("--dry-run")
import parked as P
is_project = P.prio_ladder.is_project; P.prio_ladder.is_project = lambda *a: True      # #5720: the promotion cases below use project lists; the factory case is checked at the end

now = calendar.timegm((2026, 11, 26, 14, 0, 0, 0, 0, 0))
iso = lambda h: P.iso(now - h * 3600)
I = lambda n, labels, st="OPEN", title=None, body="", upd=3, c=30: {"number": n, "title": title or f"t{n}", "state": st, "labels": labels,
                                                                   "body": body, "updatedAt": iso(upd), "createdAt": iso(c)}

# --- batch members: from the batch issue's title and its member list ---
b216 = I(216, ["ready-for-agent", "P2", "core"], title="Batch: Simplicity (#95, #96)", body="Members:\n- [ ] #95  a\n- [x] #97  b\nFixes nothing #300")
b200 = I(200, ["P2"], st="CLOSED", title="Batch: old (#50, #51)")
assert P.members(b216) == {95, 96, 97}, P.members(b216)
issues = [b216, b200, I(95, ["P2", "core"]), I(96, ["P2"]), I(97, ["P2"]), I(50, ["P3"]), I(51, ["P3", "ready-for-agent"]),
          I(60, ["manual"]), I(61, ["later"]), I(62, ["later"], upd=1), I(63, ["later"], body="Later until: 2026-12-01"),
          I(64, ["manual"], upd=5), I(65, ["later"]), I(66, ["manual", "in-progress"]),
          I(193, ["manual"], title="Questions for the owner"), I(247, ["pack", "later"], title="Polish backlog (pack)"),
          I(70, ["needs-triage"]), I(71, ["ready-for-agent", "P2"]), I(72, ["blocked", "needs-orchestrator"]),
          I(73, ["P2"], body="Blocked by: #71"), I(74, ["later"], body="due 2026-11-20")]
bm = P.batch_map(issues)
assert bm[95]["number"] == 216 and bm[50]["number"] == 200 and 71 not in bm
assert P.kind(issues[2], bm) == "batch" and P.kind(I(60, ["manual"]), bm) == "manual" and P.kind(I(61, ["later"]), bm) == "later"
assert P.kind(issues[5], bm) is None                     # its batch #200 is closed: no longer safe
assert P.kind(I(71, ["ready-for-agent"]), bm) is None

# --- #5435: a member of an OPEN batch that is blocked (label or open blocker) reads as `batch #N`; closed batch: as before ---
_held = [I(500, ["blocked", "P2"], title="Batch: h (#501)"), I(501, ["P2"]),
         I(502, ["P2"], title="Batch: w (#503)", body="Blocked by: #506"), I(503, ["P2"]),
         I(504, ["P2"], st="CLOSED", title="Batch: c (#505)"), I(505, ["P2"]), I(506, ["P2"])]
_r = dict(P.reasons(_held, [], set(), now))
assert _r[501] == "batch #500" and _r[503] == "batch #502" and _r[505] is None, _r
assert P.kind(_held[1], P.batch_map(_held)) == "batch"
# an OPEN batch keeps its member even when a newer closed batch lists it too: no orphan, no ready-for-agent back
_two = [I(510, ["blocked"], title="Batch: a (#511)"), I(511, ["P2"]), I(512, ["P2"], st="CLOSED", title="Batch: b (#511)")]
assert P.batch_map(_two)[511]["number"] == 510 and P.orphans(_two, P.batch_map(_two)) == []
# a closed batch still hands its member back
assert P.orphans(_held, P.batch_map(_held)) == [(505, 504)]

# --- orphans: batch closed, member still open without ready-for-agent -> gets it back ---
assert P.orphans(issues, bm) == [(50, 200)], P.orphans(issues, bm)     # #51 already has ready-for-agent

# --- #6771: closing a batch releases the task and skips the system items ---
mixed_batch = [I(520, ["P2"], st="CLOSED", title="Batch: mixed (#521, #522, #523)"),
               I(521, ["rolling-list"]), I(522, ["standing"]), I(523, ["P2", "pack"])]
released = P.orphans(mixed_batch, P.batch_map(mixed_batch))
assert released == [(523, 520)], released

# --- hourly alarm: later/manual 2 h+ with no owner question and no live run/PR ---
prs = [{"number": 400, "headRefName": "lane/65", "title": "x", "body": ""}, {"number": 401, "headRefName": "claude/z", "title": "y", "body": "Fixes #64"}]
qs = {60}
al = P.parked_alarms(issues, prs, qs, now)
assert [k for k, _ in al] == ["pk61", "pk74"], al                       # 60 asked, 62 too fresh, 63 dated, 64/65 PR, 66 running, 193/247 tools
assert "pk64" not in [k for k, _ in P.parked_alarms([I(64, ["manual"], upd=5)], [], set(), now)]   # #1028: manual is parked on purpose, never alarmed
assert "pk75" in [k for k, _ in P.parked_alarms([I(75, ["later"], upd=5)], [], set(), now)]
assert al[0][1] == "parked without owner question: #61", al
assert "date passed" in al[1][1], al

# --- polish lists: ready at 8 notes (#1478, was 5) OR oldest note 24 h old ---
pol = I(278, ["core"], title="Polish backlog (core)", body="Rolling list...\n\n- a (PR #1)\n- b (PR #1)", c=3)
cm = lambda h, body: {"created_at": iso(h), "body": body}
assert P.polish_notes(pol, [cm(2, "- c (PR #2)\n- d (PR #2)")]) == [now - 3 * 3600] * 2 + [now - 2 * 3600] * 2
assert not P.polish_due(pol, [cm(2, "- \n- \n- \n- \n- \n- \n- \n- \n- ")], now)           # #2729: empty "- " lines are no notes
assert not P.polish_due(pol, [cm(2, "- c (PR #2)\n- d (PR #2)")], now)                # 4 notes, oldest 3 h
assert not P.polish_due(pol, [cm(2, "- c (PR #2)\n- d (PR #2)\n- e (PR #3)")], now)   # 5 notes: no longer due (#1478)
assert P.POLISH_MAX == 8 and P.POLISH_H == 24                                          # #1478: 8 notes; the age rule stays
assert not P.polish_due(pol, [cm(2, "- c\n- d\n- e\n- f\n- g\n")], now)             # 7 notes
assert P.polish_due(pol, [cm(2, "- c\n- d\n- e\n- f\n- g\n- h")], now)              # 8 notes
assert P.polish_due({**pol, "createdAt": iso(25)}, [], now)                           # oldest note 25 h
assert not P.polish_due({**pol, "createdAt": iso(25), "body": "Rolling list..."}, [], now)
# #4495: a lane's list is handed over at most once in 24 h, flag on or off; after 24 h a full or old list is due as today
_many = "- c\n- d\n- e\n- f\n- g\n- h\n- i\n- j"
_on = P.HF.on
for _flag in (True, False):
    P.HF.on = lambda name, _f=_flag: _f if name == "polish" else _on(name)
    assert not P.polish_due(pol, [cm(2, _many)], now, now - 3600)                          # 8 notes, last list 1 h ago: wait
    assert not P.polish_due({**pol, "createdAt": iso(25)}, [], now, now - 23 * 3600)       # oldest note 25 h, last list 23 h ago: wait
    assert P.polish_due({**pol, "createdAt": iso(25)}, [], now, now - 25 * 3600) == (not _flag)   # flag on keeps the week rule (#4344)
    assert P.polish_due({**pol, "createdAt": iso(25)}, [], now, None)                      # no list before: due
P.HF.on = _on
   # no notes at all
assert not P.polish_due({**pol, "labels": ["core", "ready-for-agent"], "createdAt": iso(25)}, [], now)   # already ready
assert "## Acceptance" in P.with_acceptance(pol["body"]) and P.with_acceptance("x\n## Acceptance\n- y") == "x\n## Acceptance\n- y"

# --- night report: every open issue that is not ready-for-agent with its reason; no reason = alarm ---
rs = dict(P.reasons(issues, prs, qs, now))
assert 216 not in rs and 71 not in rs and 51 not in rs                                # ready-for-agent issues are not listed
assert rs[95] == "batch #216" and rs[60] == "manual, waiting for owner question" and rs[63] == "later until 2026-12-01"
assert rs[65] == "PR #400" and rs[66] == "running" and rs[73] == "waits for #71" and rs[72] == "blocked (needs-orchestrator)"
assert rs[193] == "owner questions list" and 247 not in rs      # #5344: a polish list is no task, so it is not listed as waiting
assert rs[50] is None and rs[61] is None and rs[70] is None and rs[74] is None, rs  # closed batch / no question / untriaged / date passed
# #4231: an open followup issue waits on purpose for a budget surplus: a reason, no alarm
assert dict(P.reasons([I(95, ["followup", "P3"])], [], set(), now))[95] == "follow-up (waits for budget surplus)"

# #2633: an open 'later' blocker is done (R.pending_nums): the dependent is not "waits for #n"
_l = [I(80, ["later"]), I(81, ["P2"], body="Blocked by: #80"), I(82, ["P2"], body="Blocked by: #83"), I(83, ["P2"])]
_r = dict(P.reasons(_l, [], set(), now))
assert _r[81] is None and _r[82] == "waits for #83", _r
t = P.night_report(issues, prs, qs, now)
assert t.startswith("NIGHT REPORT (#282): ") and "#95 batch #216" in t and "ALARM no reason: #50 #61 #62 #70 #74" in t, t

# --- the hourly tick with a fake gh: relabels orphans and due polish lists, tells the orchestrator once ---
calls, told = [], []
def _bf(a, kw):
    """#1097: long bodies come by stdin (--body-file -): record the text where the old --body text was."""
    if "--body-file" in a and kw.get("input") is not None:
        a = list(a); i = a.index("--body-file"); a[i + 1] = kw["input"]; a = tuple(a)
    return a
def fake_gh(*a, **kw):
    a = _bf(a, kw); calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues + [{**pol, "createdAt": iso(25)}]])
    if a[:2] == ("pr", "list"): return 0, json.dumps(prs)
    if a[0] == "api": return 0, "[]"
    return 0, ""
st = {}
alarms = []
P.tick(fake_gh, told.append, lambda s: None, now=now, questions=lambda: qs, st=st, api=lambda *a: (0, "[]"), alarm=lambda *a, **k: alarms.append((*a, k.get('every'))))
edits = [a for a in calls if a[:2] == ("issue", "edit")]
assert ("issue", "edit", "50", "--add-label", "ready-for-agent") in edits, edits
pe = next(a for a in edits if a[2] == "278")
assert "ready-for-agent" in pe and "P3" in pe and "--body-file" in pe, pe
assert any(a[:3] == ("issue", "comment", "50") for a in calls)
assert len(told) == 1 and "#50" in told[0] and "#278" in told[0], told
assert "parked without owner question" not in told[0], told                           # #1028: parked alarms go through alerts (alarm), not tell
assert alarms == [("parked", "#61", "parked without owner question: #61", 1440), ("parked", "#74", "parked without owner question: #74 (date passed: 2026-11-20)", 1440)], alarms
told.clear(); P.tick(fake_gh, told.append, lambda s: None, now=now + 600, questions=lambda: qs, st=st, api=lambda *a: (0, "[]"))
assert told == [], told                                                               # at most once an hour
calls.clear(); P.tick(lambda *a: (1, "boom"), told.append, lambda s: None, now=now + 7200, questions=lambda: qs, st=st)
assert told == []                                                                     # gh error: nothing done
# --- #1028: alerts.py sends the same parked notice at most once per day (every=1440) ---
import alerts
import alerts as _AL; _AL.R.CFG['alarm_digest_h'] = 0   # #1334: these tests check the routing at once, the digest has its own tests in test_alerts.py
sent = []
for dt in (0, 3600 * 5, 3600 * 25):
    alerts.raise_alarm("parked", "#61", "x", now=now + dt, path=P.R.RUNS / "a1028.json", orch_state="live", health={}, every=1440, tell=lambda t: sent.append(t) or 0)
assert len(sent) == 2, sent                                                           # day 0 sent, +5 h held back, +25 h sent
print("parked tests OK")

# --- #978: comments are read with the real `gh api` argument shape (no --repo), past the first 100, unreadable = skipped ---
argv = []
def fake_run(cmd, **kw):
    argv.append(cmd); pg = int(cmd[-1].rsplit("&page=", 1)[1])
    return 0, json.dumps([{"body": "- n", "created_at": iso(1)}] * (100 if pg == 1 else 7))
P.R.run, _run0 = fake_run, P.R.run
try: cs = P.list_comments(278)
finally: P.R.run = _run0
assert len(cs) == 107 and len(argv) == 2, (len(cs), argv)
assert argv[0][:2] == ["gh", "api"] and "--repo" not in argv[0] and argv[0][2].startswith("repos/") and "per_page=100" in argv[0][2], argv[0]
assert P.list_comments(1, lambda *a: (1, "unknown flag")) is None and P.list_comments(1, lambda *a: (0, "not json")) is None

# --- #978: a list labelled `later` with many comments is promoted; a list over 8 notes hands 8 and keeps the rest ---
many = I(247, ["pack", "later"], title="Polish backlog (pack)", body="Rolling list...\n\n- a0", c=2)
cms = [cm(1, f"- a{k}") for k in range(1, 12)]            # 12 notes
assert P.polish_due(many, cms, now) and P.polish_due(many, cms[:7], now) and not P.polish_due(many, cms[:6], now)   # #1478: 8 notes
head, rest = P.split_list(many, cms)
assert head.count("\n- ") == 8 and rest == [f"- a{k}" for k in range(8, 12)], (head, rest)
assert P.split_list(many, cms[:6]) == (None, [])
calls.clear(); told.clear()
def gh978(*a, **kw):
    a = _bf(a, kw); calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**many, "labels": [{"name": l} for l in many["labels"]]}])
    if a[:2] == ("pr", "list"): return 0, "[]"
    return 0, ""
P.tick(gh978, told.append, lambda s: None, now=now, questions=lambda: set(), st={}, api=lambda *a: (0, json.dumps(cms)))
cr = [a for a in calls if a[:2] == ("issue", "create")]
assert len(cr) == 1 and "- a8" in cr[0][-1] and "- a7" not in cr[0][-1] and "rolling-list" in cr[0] and "later" not in cr[0], cr
ed = next(a for a in calls if a[:3] == ("issue", "edit", "247"))
assert "ready-for-agent" in ed and "Exactly the 8 notes" in ed[ed.index("--body-file") + 1] and calls.index(cr[0]) < calls.index(ed)
calls.clear()
P.tick(gh978, told.append, lambda s: None, now=now, questions=lambda: set(), st={}, api=lambda *a: (1, "unknown flag: --repo"))
assert not any(a[0] == "issue" and a[1] in ("edit", "create") and a[2:3] != ("list",) for a in calls[2:]), calls   # unreadable comments: nothing done
# --- #1474 (reopened): a promoted list that already carries a P label (the observer adds P2 to a P-less one) ends with ONE P label ---
calls.clear()
withp = {**many, "labels": ["pack", "later", "P2"]}
def gh1474(*a, **kw):
    a = _bf(a, kw); calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**withp, "labels": [{"name": l} for l in withp["labels"]]}])
    if a[:2] == ("pr", "list"): return 0, "[]"
    return 0, ""
P.tick(gh1474, told.append, lambda s: None, now=now, questions=lambda: set(), st={}, api=lambda *a: (0, json.dumps(cms)))
ed = next(a for a in calls if a[:3] == ("issue", "edit", "247"))
assert "P3" in ed and [ed[k + 1] for k, x in enumerate(ed) if x == "--remove-label"].count("P2") == 1, ed
assert [ed[k + 1] for k, x in enumerate(ed) if x == "--remove-label"].count("P2") == 1, ed
print("ok #978 parked")

# --- #978 (reopened): one promoted batch per lane, one collecting list per lane, hourly limit survives a reload, no note lost ---
def world(lists, cmts):
    """fake gh over `lists` (issue dicts) + comments by number; records every write."""
    w = {"calls": [], "next": 2000}
    def g(*a, **kw):
        a = _bf(a, kw); w["calls"].append(a)
        if a[:2] == ("issue", "list"): return 0, json.dumps([{**x, "labels": [{"name": l} for l in x["labels"]]} for x in lists])
        if a[:2] == ("pr", "list"): return 0, "[]"
        if a[:2] == ("issue", "create"): w["next"] += 1; return 0, f"https://github.com/o/r/issues/{w['next']}"
        return 0, ""
    w["gh"] = g
    w["api"] = lambda path: (0, json.dumps(cmts.get(int(path.split("/issues/")[1].split("/")[0]), [])))
    return w
def run_tick(w, **kw):
    told = []
    P.tick(w["gh"], told.append, lambda s: None, now=now, questions=lambda: set(), st=kw.pop("st", {}), api=lambda *a: w["api"](*a), **kw)
    return told
writes = lambda w, *k: [a for a in w["calls"] if a[:2] in k]
due = lambda n, lane, labels=(), c=30: I(n, [lane, *labels], title=f"Polish backlog ({lane})", body="Rolling list...\n\n- a", c=c)

# 1. a promoted batch of the lane is open -> nothing more is promoted, no list is created (the other lane is unaffected)
busy = [due(300, "core", ["ready-for-agent", "P3"]), due(301, "core", ["later"]), due(302, "pack", ["later"])]
w = world(busy, {301: [cm(1, f"- n{k}") for k in range(12)], 302: [cm(1, "- p1")]})
run_tick(w)
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["302"], w["calls"]
assert not writes(w, ("issue", "create")), w["calls"]
busy[0]["labels"] = ["core", "in-progress"]                        # running counts as promoted too
w = world(busy, {301: [cm(1, f"- n{k}") for k in range(12)]}); run_tick(w)
assert not [a for a in writes(w, ("issue", "edit")) if a[2] == "301"], w["calls"]

# 2. promotion with an existing collecting list creates none: the carried notes are a comment on it
lists = [due(310, "core", ["later"], c=40), due(311, "core", ["later"], c=2)]
w = world(lists, {310: [cm(1, f"- n{k}") for k in range(11)], 311: []})
run_tick(w)
assert not writes(w, ("issue", "create")), w["calls"]
cc = [a for a in writes(w, ("issue", "comment")) if a[2] == "311"]
assert len(cc) == 1 and cc[0][-1] == "- n7\n- n8\n- n9\n- n10", cc
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["310"]
# only ONE list of a lane is promoted per tick, even when two are due
lists = [due(320, "core", ["later"], c=40), due(321, "core", ["later"], c=39)]
w = world(lists, {}); run_tick(w)
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["320"], w["calls"]

# 3. the once-per-hour limit lives on disk: a fresh process state (watchdog reload) does not promote again
P._st.clear(); P.AT_FILE = P.R.RUNS / "parked-at-test.json"
if P.AT_FILE.exists(): P.AT_FILE.unlink()
w = world([due(330, "pack", ["later"], c=40)], {})
run_tick(w, st=None); assert writes(w, ("issue", "edit")), "first tick must run"
P._st.clear()                                                      # = reload: the in-memory state is gone
w2 = world([due(331, "pack", ["later"], c=40)], {}); run_tick(w2, st=None)
assert not w2["calls"], w2["calls"]                                # nothing read, nothing written
P.AT_FILE.write_text("not json"); P._st.clear()                    # a broken state file means 'run', never a crash
w3 = world([due(332, "pack", ["later"], c=40)], {}); run_tick(w3, st=None); assert writes(w3, ("issue", "edit"))

# 4. #247: a `later` pack list with more than 100 comments is promoted through the real pager (2 pages), 8 notes + carry
pages = []
def api247(path):
    pg = int(path.rsplit("&page=", 1)[1]); pages.append(pg)
    return 0, json.dumps([cm(1, "- q")] * (100 if pg == 1 else 20))
w = world([I(247, ["pack", "later"], title="Polish backlog (pack)", body="Rolling list...\n\n- a", c=50)], {}); w["api"] = api247
run_tick(w)
assert pages == [1, 2], pages
assert len(writes(w, ("issue", "create"))) == 1 and writes(w, ("issue", "create"))[0][-1].count("\n- ") == 113, w["calls"]   # 121 notes - 8 = 113
assert any(a[2] == "247" and "ready-for-agent" in a for a in writes(w, ("issue", "edit")))

# 5. no note lost: a failed create / carry-comment leaves the list untouched; a failed edit undoes the carry
for fail in (("issue", "create"), ("issue", "comment")):
    lists = [due(340, "core", ["later"], c=40)] + ([due(341, "core", ["later"], c=2)] if fail[1] == "comment" else [])
    w = world(lists, {340: [cm(1, f"- n{k}") for k in range(11)]}); g0 = w["gh"]
    w["gh"] = lambda *a, g0=g0, fail=fail, **kw: (1, "boom") if a[:2] == fail else g0(*a, **kw)
    run_tick(w)
    assert not [a for a in writes(w, ("issue", "edit")) if a[2] == "340"], (fail, w["calls"])
lists = [due(350, "core", ["later"], c=40)]
w = world(lists, {350: [cm(1, f"- n{k}") for k in range(11)]}); g0 = w["gh"]
w["gh"] = lambda *a, **kw: (1, "boom") if a[:2] == ("issue", "edit") else g0(*a, **kw)
run_tick(w)
assert any(a[:3] == ("issue", "close", "2001") for a in w["calls"]), w["calls"]      # the carried list is closed again: the notes stay in #350
assert (P.R.RUNS / "polish-core.num").read_text() == "2001"                            # the new list is cached, as post_polish does
# a failed edit with a collecting list deletes the carried comment through the real `gh api` runner (R.run, no --repo)
lists = [due(360, "core", ["later"], c=40), due(361, "core", ["later"], c=2)]
w = world(lists, {360: [cm(1, f"- n{k}") for k in range(11)], 361: []}); g0 = w["gh"]
w["gh"] = lambda *a, **kw: ((1, "boom") if a[:2] == ("issue", "edit") else
                      (0, "https://github.com/o/r/issues/361#issuecomment-777") if a[:2] == ("issue", "comment") else g0(*a, **kw))
runs, run0 = [], P.R.run
def rec_run(cmd, **kw):
    runs.append(cmd)
    return (0, "") if "DELETE" in cmd else w["api"](cmd[2])
P.R.run = rec_run
try: P.tick(w["gh"], [].append, lambda s: None, now=now, questions=lambda: set(), st={})   # api=None: the production path
finally: P.R.run = run0
dels = [c for c in runs if "DELETE" in c]
assert dels == [["gh", "api", "-X", "DELETE", f"repos/{P.R.REPO}/issues/comments/777"]], runs
assert not any("--repo" in c for c in runs), runs
assert not any(a[:2] == ("api",) or a[:1] == ("api",) for a in w["calls"]), w["calls"]   # never through R.gh
P.AT_FILE.unlink(missing_ok=True)
print("ok #978 parked (reopened)")

# --- #3063: a list made after the tick's snapshot (post_polish) is the collecting list: the carry never opens a second one ---
_snap = [due(390, "core", ["later"], c=40)]
_late = I(391, ["core", "later"], title="Polish backlog (core)", body="Rolling list...\n\n- z", c=1)
w = world(_snap, {390: [cm(1, f"- n{k}") for k in range(11)]}); _g0 = w["gh"]
def _g3063(*a, **kw):
    if a[:2] == ("issue", "list") and "--search" in a:       # the live lookup inside the promotion sees the new list
        w["calls"].append(a); return 0, json.dumps([{**x, "labels": [{"name": l} for l in x["labels"]]} for x in (_snap[0], _late)])
    return _g0(*a, **kw)
w["gh"] = _g3063
run_tick(w)
assert not writes(w, ("issue", "create")), w["calls"]
assert [a[2] for a in writes(w, ("issue", "comment")) if a[2] == "391"] == ["391"], w["calls"]
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["390"], w["calls"]
# an unreadable live lookup falls back to the snapshot (no crash, no lost note)
w = world([due(392, "core", ["later"], c=40)], {392: [cm(1, f"- n{k}") for k in range(11)]}); _g1 = w["gh"]
w["gh"] = lambda *a, **kw: (1, "502") if a[:2] == ("issue", "list") and "--search" in a and "closed" not in a else _g1(*a, **kw)
run_tick(w); assert len(writes(w, ("issue", "create"))) == 1, w["calls"]
print("ok #3063 one polish list per lane")

# --- #1097: long bodies by stdin (never argv), a crashing gh leaves no half-done promotion, long lists are chunked ---
seen_input = []
def stdin_gh(base):
    def g(*a, **kw):
        if kw.get("input") is not None: seen_input.append((a, kw["input"]))
        assert all(len(str(x)) < 8000 for x in a), "a long text on the command line (WinError 206)"
        return base(*a, **kw)
    return g
big = [f"- note {k:05d} " + "x" * 90 for k in range(600)]            # ~ 60,000+ chars of notes
assert len("\n".join(big)) > 60000
for lists in ([due(370, "core", ["later"], c=40), due(371, "core", ["later"], c=2)], [due(372, "core", ["later"], c=40)]):
    seen_input.clear()
    w = world(lists, {lists[0]["number"]: [cm(1, "\n".join(big))]}); w["gh"] = stdin_gh(w["gh"]); run_tick(w)
    assert seen_input and sum(len(t) for _, t in seen_input if t.startswith("- ") or "- note" in t) > 55000, "the long list goes by stdin"
    assert all("--body-file" in a and a[a.index("--body-file") + 1] == "-" for a, _ in seen_input), seen_input
    assert not any("--body" in a for a in w["calls"]), "no --body argument"
    # cap: no single comment/body is over MAX_BODY, and every note survives in some chunk
    parts = [t for a, t in seen_input if a[:2] in (("issue", "comment"), ("issue", "create"))]
    assert all(len(t) <= P.MAX_BODY + 300 for t in parts) and len(parts) >= 3, [len(t) for t in parts]
    assert sum(t.count("- note") for t in parts) == 600 + 0 - 8 or sum(t.count("- note") for t in parts) >= 592, "no note lost"
assert P.chunks(["- a" * 10] * 50, 100) and all(len(c) <= 100 for c in P.chunks(["- a" * 10] * 50, 100))

# a gh that RAISES (FileNotFoundError, WinError 206) inside the tick: no half-done promotion, and the next tick creates no second list
P.AT_FILE = P.R.RUNS / "parked-at-test.json"; P.AT_FILE.unlink(missing_ok=True)
lists = [due(380, "core", ["later"], c=40)]
cmts = {380: [cm(1, f"- n{k}") for k in range(11)]}
created = []
def boom_world():
    w = world(lists, cmts); g0 = w["gh"]
    def g(*a, **kw):
        if a[:2] == ("issue", "create"):
            created.append(a); w["calls"].append(a); n = 2100 + len(created)
            lists.append(I(n, ["core", "later"], title="Polish backlog (core)", body="Rolling list...\n\n- n7", c=1))
            return 0, f"https://github.com/o/r/issues/{n}"
        if a[:2] == ("issue", "edit"): raise FileNotFoundError(2, "The filename or extension is too long", None, 206, None)
        if a[:2] == ("issue", "close"): raise FileNotFoundError(2, "The filename or extension is too long", None, 206, None)   # even the undo fails
        return g0(*a, **kw)
    w["gh"] = g; return w
st = {}
w = boom_world(); told = []
P.tick(w["gh"], told.append, lambda s: None, now=now, questions=lambda: set(), st=st, api=lambda *a: w["api"](*a))   # must not raise
assert len(created) == 1
w = boom_world()
P.tick(w["gh"], told.append, lambda s: None, now=now + 7200, questions=lambda: set(), st=st, api=lambda *a: w["api"](*a))
assert len(created) == 1, created                                    # tick 2: the earlier list is the collecting list, no second issue
# the cap is a limit of the whole list: the rolling body is chunked (oldest first), see MAX_BODY above
P.AT_FILE.unlink(missing_ok=True)
print("ok #1097 parked")

# --- #6445: The hourly parked pass leaves releases to the inbox. ---
_ub = [I(900, ["blocked"], st="CLOSED"), I(901, ["blocked"]), I(902, ["pack"], body="x"),
       I(910, ["blocked", "pack"], body="Blocked by: #900"),                     # all blockers closed: unblock
       I(911, ["blocked", "pack"], body="Blocked by: #900, #901"),               # #901 still open: stays
       I(912, ["blocked", "ready-for-human"], body="Blocked by: #900"),          # waits for the owner: never touched
       I(913, ["blocked", "later"], body="Blocked by: #900"),                    # parked on purpose
       I(914, ["blocked", "in-progress"], body="Blocked by: #900"),
       I(915, ["blocked"], body="no blocker line"),                              # no 'Blocked by' at all: stays
       I(916, ["blocked"], body="Blocked by: #999999"),                          # blocker unknown: stays
       I(917, ["pack"], body="Blocked by: #900")]                                # not labelled blocked: nothing to do
assert [n for n, _ in P.unblockable(_ub)] == [910], P.unblockable(_ub)
_c2, _t2 = [], []
def _gh2(*a, **kw):
    _c2.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in _ub])
    if a[:2] == ("pr", "list"): return 0, "[]"
    return 0, ""
P.tick(_gh2, _t2.append, lambda s: None, now=now, questions=lambda: set(), st={}, api=lambda *a: (0, "[]"), alarm=lambda *a, **k: None)
assert ("issue", "edit", "910", "--remove-label", "blocked", "--add-label", "ready-for-agent") not in _c2, _c2
assert not [a for a in _c2 if a[:2] == ("issue", "edit") and a[2] in ("911", "912", "913", "914", "915", "916", "917")], _c2
assert not any("#910" in t and "unblocked" in t for t in _t2), _t2
print("#1708 unblock tests OK")

# --- #3499: the pinned phone-links issue (desks.MARK in its body) is a standing issue: it has a reason, it is not in the "no reason" list ---
import desks as _D
_ph = I(317, ["manual"], title="Cloud desks: phone links", body=_D.MARK + "\n## Phone links (open in the Claude app)\n")
assert P.reason(_ph, [_ph], [], set(), P.batch_map([_ph]), now) == "standing phone links", P.reason(_ph, [_ph], [], set(), P.batch_map([_ph]), now)
_other = I(318, ["manual"], title="something else", body="no marker here")
assert P.reason(_other, [_other], [], set(), P.batch_map([_other]), now) is None
assert "ALARM no reason" not in P.night_report([_ph], [], set(), now), P.night_report([_ph], [], set(), now)
assert "ALARM no reason: #318" in P.night_report([_ph, _other], [], set(), now)
print("#3499 phone-links reason tests OK")

# --- #3525: a promoted polish list gets model:sonnet + effort:medium (kept when it has one); a collecting list gets none ---
def _adds(a): return [a[k + 1] for k, x in enumerate(a) if x == "--add-label"]
w = world([due(330, "pack", ["later"], c=40)], {}); run_tick(w)
ad = _adds(next(a for a in writes(w, ("issue", "edit")) if a[2] == "330"))
assert "model:sonnet" in ad and "effort:medium" in ad, ad
w = world([due(331, "pack", ["later", "model:opus", "effort:high"], c=40)], {}); run_tick(w)
ad = _adds(next(a for a in writes(w, ("issue", "edit")) if a[2] == "331"))
assert not [x for x in ad if x.startswith(("model:", "effort:"))], ad                     # has both: nothing added
w = world([due(332, "pack", ["later", "model:opus"], c=40)], {}); run_tick(w)
ad = _adds(next(a for a in writes(w, ("issue", "edit")) if a[2] == "332"))
assert "effort:medium" in ad and not any(x.startswith("model:") for x in ad), ad          # only the missing kind
w = world([due(333, "pack", ["later"], c=2)], {}); run_tick(w)
assert not writes(w, ("issue", "edit")) and not writes(w, ("issue", "create")), w["calls"]   # still collecting: no labels
print("ok #3525 labels")

# --- #3649: a released list that waits for an open issue holds no slot; an unblocked or running one still does ---
_blk = I(9, ["pack"], title="blocker", body="x")
_hold = {**due(340, "pack", ["ready-for-agent", "P3"]), "body": "Rolling list...\n\nBlocked by: #9"}
w = world([_blk, _hold, due(341, "pack", ["later"], c=40)], {341: []}); run_tick(w)
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["341"], w["calls"]
_free = {**_hold, "body": "Rolling list...\n\nBlocked by: #8"}         # blocker #8 is not open: not blocked
w = world([_blk, _free, due(341, "pack", ["later"], c=40)], {341: []}); run_tick(w)
assert not [a for a in writes(w, ("issue", "edit")) if a[2] == "341"], w["calls"]
_run = {**_hold, "labels": ["pack", "in-progress"]}
w = world([_blk, _run, due(341, "pack", ["later"], c=40)], {341: []}); run_tick(w)
assert not [a for a in writes(w, ("issue", "edit")) if a[2] == "341"], w["calls"]
print("ok #3649 blocked list frees slot")

# --- #5225: a note that was in the task part of a closed (merged) polish list is not carried into a new one ---
def closed(n, body, comments=(), reason="COMPLETED"):
    return {**I(n, ["core"], st="CLOSED", title="Polish backlog (core)", body=body), "stateReason": reason, "comments": [{"body": c} for c in comments]}
_split = closed(360, "Rolling list..., first batch.\n\n## Notes for this PR\n- d1\n- d2\n\n## Acceptance\n- Exactly the 2 notes under 'Notes for this PR' are done.\n- All suites green.\n",
                ["- later1"])                                              # comments of a split list were never its task
_whole = closed(361, P.with_acceptance("Rolling list...\n\n- d3"), ["- d4"])      # an unsplit list: body and comments were the task
_twin = closed(362, "Rolling list...\n\n- twin1")                                # folded twin / failed promotion: never worked on
_dropped = closed(363, P.with_acceptance("Rolling list...\n\n- np1"), reason="NOT_PLANNED")
_closed = [_split, _whole, _twin, _dropped]
def world5225(lists, cmts, closed_rc=0):
    w = world(lists, cmts); g0 = w["gh"]
    def g(*a, **kw):
        if a[:2] == ("issue", "list") and "closed" in a: w["calls"].append(a); return closed_rc, json.dumps(_closed)
        return g0(*a, **kw)
    w["gh"] = g
    return w
edit_body = lambda w, n: next(a[a.index("--body-file") + 1] for a in writes(w, ("issue", "edit")) if a[2] == n and "--body-file" in a)
_new = ["- d1", "- d2 ", "- later1", "- d3", "- d4", "- twin1", "- np1"]
# 1. a long list: done notes are in neither the task nor the carry
w = world5225([due(370, "core", ["later"], c=40)], {370: [cm(1, "\n".join(_new + [f"- n{k}" for k in range(8)]))]}); run_tick(w)
body = edit_body(w, "370"); carried = writes(w, ("issue", "create"))[0][-1]
task = [l for l in body.split("## Acceptance")[0].splitlines() if l.startswith("- ")]
assert task == ["- a", "- later1", "- twin1", "- np1", "- n0", "- n1", "- n2", "- n3"], task
assert [l for l in carried.splitlines() if l.startswith("- ")] == ["- n4", "- n5", "- n6", "- n7"], carried
# 2. a short list (no split): the done notes are removed from the task, and its comments (which still hold them) are ignored
w = world5225([due(371, "core", ["later"], c=40)], {371: [cm(1, "- d1\n- fresh")]}); run_tick(w)
body = edit_body(w, "371")
assert [l for l in body.split("## Acceptance")[0].splitlines() if l.startswith("- ")] == ["- a", "- fresh"], body
assert "Exactly the 2 notes" in body and "d1" not in body and not writes(w, ("issue", "create")), body
# 3. done notes do not count towards a full list, and a list with only done notes is not promoted
w = world5225([due(372, "core", ["later"], c=2)], {372: [cm(1, "- d1\n- d2\n- d3\n- d4\n- x1\n- x2\n- x3")]}); run_tick(w)
assert not writes(w, ("issue", "edit")), w["calls"]
w = world5225([I(373, ["core", "later"], title="Polish backlog (core)", body="Rolling list...\n\n- d1\n- d2", c=40)], {373: []}); run_tick(w)
assert not writes(w, ("issue", "edit")), w["calls"]
# 4. closed lists unreadable: nothing is promoted (the next tick tries again)
w = world5225([due(374, "core", ["later"], c=40)], {374: []}, closed_rc=1); run_tick(w)
assert not writes(w, ("issue", "edit")), w["calls"]
# 5. a twin fold moves no done note
w = world5225([], {380: [cm(1, "- d1\n- keepme")]})
_on = P.HF.on; P.HF.on = lambda name: True if name == "polish" else _on(name)
try: assert P._merge_twin(w["gh"], {"number": 381}, I(380, ["core"], title="Polish backlog (core)", body="Rolling list..."), lambda *a: w["api"](*a), done={"- d1"})
finally: P.HF.on = _on
assert writes(w, ("issue", "comment"))[0][-1] == "- keepme", w["calls"]
print("ok #5225 done notes are not re-served")

# --- #4495 (reopened 22 Dec): the lane's promotion time survives a watchdog restart ---
P.AT_FILE = P.R.RUNS / "parked-at-test.json"; P._st.clear()
P.AT_FILE.write_text(json.dumps({"at": now - 2 * 3600, "polish_at": {"core": now - 2 * 3600}}))   # promoted 2 h ago, then the process restarted
full = {390: [cm(1, f"- n{k}") for k in range(8)]}
for t in range(2):                                                 # the first tick after the restart, then the next one
    P.AT_FILE.write_text(json.dumps({**json.loads(P.AT_FILE.read_text()), "at": now - 2 * 3600})); P._st.clear()
    w = world([due(390, "core", ["rolling-list"], c=2)], full); run_tick(w, st=None)
    assert not writes(w, ("issue", "edit")) and not writes(w, ("issue", "create")), (t, w["calls"])
assert json.loads(P.AT_FILE.read_text())["polish_at"] == {"core": now - 2 * 3600}, P.AT_FILE.read_text()
# a list whose oldest note is 24 h old still becomes ready once the lane's last promotion is over 24 h old, also right after a restart (flag off)
P.AT_FILE.write_text(json.dumps({"at": now - 2 * 3600, "polish_at": {"core": now - 25 * 3600}})); P._st.clear()
w = world([due(391, "core", ["rolling-list"], c=25)], {}); _on = P.HF.on; P.HF.on = lambda name: False if name == "polish" else _on(name)
try: run_tick(w, st=None)
finally: P.HF.on = _on
assert [a[2] for a in writes(w, ("issue", "edit")) if "ready-for-agent" in a] == ["391"], w["calls"]
# notes posted in between go to the lane's one open list: post_polish comments on it and creates no second list
w = world([I(392, ["core", "rolling-list"], title="Polish backlog (core)", body="Rolling list...\n\n- a", c=1),
           due(393, "core", ["ready-for-agent"], c=30)], {})
_gh = P.R.gh; P.R.gh = w["gh"]
try: P.R.post_polish(7, "core", 5, "first note; second note")
finally: P.R.gh = _gh
assert [a[2] for a in writes(w, ("issue", "comment"))] == ["392"] and not writes(w, ("issue", "create")), w["calls"]
P.AT_FILE.unlink(missing_ok=True)
print("ok #4495 promotion time survives a restart")

# #5720: a factory polish list is rung 5 (nice to have): it is never promoted; a game one is
assert not is_project(["pack", "area:factory", "rolling-list"]) and is_project(["core", "rolling-list"])
