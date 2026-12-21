"""#5067 area (a), blocker hygiene: a fake backlog with EVERY case; the test fails with the list of issues that break the rule.
Pure (no import of runner / watchdog / board): the other files are read as TEXT or through ast. Run: python3 tools/runner/test_blocker_hygiene.py"""
import ast, json, os, re, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import blocker_hygiene as BH

def I(n, labels=(), body="", title=None):
    return {"number": n, "title": title or f"task {n}", "body": body, "labels": [{"name": l} for l in labels]}

R = "ready-for-agent"
OPEN = [
    I(100, [R], title="Polish backlog (runner): rolling list"), I(101, [R], "Blocked by: #100"),                     # a rolling list never closes: it must not block
    I(105, [R], title="Follow-up (tools): rolling list of leftover findings"), I(106, [R], "Blocked by: #105"),
    I(110, ["later"], "Hold: 1 Jan"), I(111, [R], "Blocked by: #110"),                                              # a later issue is put aside: it must not block
    I(120, ["manual"], "Hold: the owner's click"), I(121, [R], "Blocked by: #120"), I(122, [R], "Blocked by: #120, #123"), I(123, [R]),   # held root: manual
    I(130, ["blocked"], "Hold: waits for a key"), I(131, [R], "Blocked by: #130"),                                   # held root: blocked label
    I(140, [R]), I(141, [R], "Blocked by: #140"),                                                                    # held root: the picker holds it (working.json)
    I(150, [R]), I(151, [R], "Blocked by: #150"), I(152, [R], "Blocked by: #151"),                                   # a chain
    I(160, [R], "Blocked by: #999, #150"),                                                                           # a closed number in the line
    I(170, ["manual"], "just some text"),                                                                            # held with no written reason
    I(180, [R], "Acceptance: x"),                                                                                    # clean
    I(190, [R, "in-progress"]), I(191, [R], "Blocked by: #190"),                                                     # a running blocker is not held
]
HELD = {"refused": [140]}
CLOSED = {999}

def check(issues, held, closed, expect, what):
    got = BH.broken(issues, held, closed)
    assert got == expect, f"{what}: the rule finds\n  " + "\n  ".join(got) + "\nexpected\n  " + "\n  ".join(expect)

# 1. every case, exact: the list is what the owner reads
check(OPEN, HELD, CLOSED, [
    "#160: 'Blocked by' names closed #999",
    "#120: held (manual) and blocks 2: #121, #122",
    "#130: held (blocked) and blocks 1: #131",
    "#140: held (picker: refused) and blocks 1: #141",
    "#151: a blocker that is itself blocked",
    "#170: held with no written reason",
], "the fake backlog")
r = BH.review(OPEN, HELD, CLOSED)
assert r["stale"] == {160: [999]} and r["chains"] == [151] and r["no_reason"] == [170], r
assert [x["n"] for x in r["roots"]] == [120, 130, 140], r["roots"]
for n in (101, 106, 111): assert n not in r["blocked"], (n, "blocked by a rolling or later issue")
assert 191 not in {n for x in r["roots"] for n in x["blocks"]}, "a running blocker is not a held root"
assert set(r["blocked"]) == {121, 122, 130, 131, 141, 151, 152, 160, 191}, r["blocked"]
assert r["total"] == len(OPEN) and r["free"] == len(OPEN) - len(r["blocked"]) and 180 in r["ready"] and 121 not in r["ready"], r
# 2. closed list incomplete (the cache could not read the list = nothing is judged) = no stale claim and no edit; a clean backlog has an empty list
assert BH.review(OPEN, HELD, ())["stale"] == {}
check([i for i in OPEN if i["number"] in (180, 190, 191)], {}, (), [], "a clean backlog")
check([I(1, [R]), I(2, [R], "Blocked by: none"), I(3, [R], "Blocked by: #1")], {}, (), [], "a free issue and a plain blocked one")
# the picker's reason text: a bare 'blocked' label with a Blocked by line already has its reason
assert BH.broken([I(1, ["later"], "Parked: until Jan")], {}, ()) == [] and BH.broken([I(1, ["later"], "x")], {}, ()) == ["#1: held with no written reason"]
assert BH.broken([I(1, ["manual"], "x") | {"comments": [{"body": "Hold: waits for the key"}]}], {}, ()) == []

# 3. strip_closed on many line shapes; an open number is never removed
S = lambda body, *closed: BH.strip_closed(body, set(closed))
assert S("Blocked by: #12", 12) == ("", [12])
assert S("a\nBlocked by: #12\n\nb", 12) == ("a\n\nb", [12])
assert S("Blocked by: #12, #15", 12) == ("Blocked by: #15", [12]) and S("Blocked by: #12, #15", 15) == ("Blocked by: #12", [15])
assert S("Blocked by: #12, #13 and #14", 14) == ("Blocked by: #12, #13", [14]) and S("Blocked by: #12, #13 and #14", 13) == ("Blocked by: #12, #14", [13])
assert S("Blocked by: #12 and #15 (x)", 15) == ("Blocked by: #12 (x)", [15])
assert S("Blocked by: #12, #15", 12, 15) == ("", [12, 15])
assert S("Blocked by: #12, #12", 12) == ("", [12])
assert S("Blocked by: #12", 15) == ("Blocked by: #12", []) and S("Blocked by: #12, #15", 20) == ("Blocked by: #12, #15", [])      # not closed = untouched
assert S("Blocked by: none", 12) == ("Blocked by: none", []) and S("Blocked by: #123", 12) == ("Blocked by: #123", [])           # #12 is not a prefix of #123
assert S("Related: #12\nBlocked by: #13", 12) == ("Related: #12\nBlocked by: #13", [])                                      # only 'Blocked by' lines are touched
assert S("- Blocked by: #12 and waits for the header", 12)[0] == "(was blocked by 12, closed) waits for the header", S("- Blocked by: #12 and waits for the header", 12)
b, gone = S("**Blocked by:** #12 \u2014 waits\r\nnext\r\n", 12)
assert b == "(was blocked by 12, closed) \u2014 waits\r\nnext\r\n" and gone == [12] and not BH.in_line(b), b      # CRLF kept, the text stays, the line no longer names a blocker
b, gone = S("Blocked by: #12 (a), #15\r\nrest", 15)
assert b == "Blocked by: #12 (a)\r\nrest", b
assert S("", 1) == ("", []) and S(None, 1) == ("", [])
for body in ("Blocked by: #1, #2, #3\nBlocked by: #4 (x)\ntext #1", "> Blocked by #7 and #8"):      # whatever is removed, no open number goes and the closed one is gone
    for closed in ({1}, {2, 3}, {4}, {7}, {8}, {1, 2, 3, 4, 7, 8}):
        nb, gone = S(body, *closed); keep = set(BH.in_line(body)) - closed
        assert set(BH.in_line(nb)) == keep and set(gone) == set(BH.in_line(body)) & closed, (body, closed, nb, gone)

# 4. clean(): live state decides; an open or unreadable blocker is never dropped; the blocked label is left to the groomer
class Live:
    def __init__(s, issues): s.i = issues; s.writes, s.notes, s.fail, s.reads = [], [], False, []
    def read(s, n): s.reads.append(n); return s.i.get(n)
    def write(s, n, body): s.writes.append((n, body)); return not s.fail
    def note(s, n, t): s.notes.append((n, t))
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999, #150", "labels": [{"name": R}]}, 999: {"state": "CLOSED"}, 150: {"state": "OPEN"}})
assert BH.clean({160: [999, 150]}, L.read, L.write, L.note) == [160] and L.writes == [(160, "Blocked by: #150")] and "#999 closed" in L.notes[0][1], (L.writes, L.notes)
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}, 999: {"state": "OPEN"}})          # the cache was behind: the issue was reopened or is new
assert BH.clean({160: [999]}, L.read, L.write, L.note) == [] and L.writes == []
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}})                                      # the blocker is unreadable: not CLOSED = no edit
assert BH.clean({160: [999]}, L.read, L.write, L.note) == [] and L.writes == []
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}, 999: {"state": "MERGED"}})           # only CLOSED counts
assert BH.clean({160: [999]}, L.read, L.write, L.note) == [] and L.writes == []
L = Live({160: {"state": "CLOSED", "body": "Blocked by: #999", "labels": []}, 999: {"state": "CLOSED"}})         # the issue itself closed
assert BH.clean({160: [999]}, L.read, L.write, L.note) == []
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": [{"name": "blocked"}]}, 999: {"state": "CLOSED"}})
assert BH.clean({160: [999]}, L.read, L.write, L.note) == [] and L.writes == []
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}, 999: {"state": "CLOSED"}, 161: None}); L.fail = True      # a failed write: no note, not counted
assert BH.clean({160: [999], 161: [999]}, L.read, L.write, L.note) == [] and L.notes == []
many = {n: {"state": "OPEN", "body": "Blocked by: #999", "labels": []} for n in range(200, 212)}; many[999] = {"state": "CLOSED"}
L = Live(many); assert len(BH.clean({n: [999] for n in range(200, 212)}, L.read, L.write, L.note)) == BH.EDITS_MAX
L = Live({160: {"state": "OPEN", "body": "Blocked by: #999, #150", "labels": []}, 999: {"state": "CLOSED"}})      # a boom in a read = the caller's try (tick) keeps the pass alive
def boom(n): raise OSError("net")
runs = tempfile.mkdtemp(prefix="bh-"); notes = []
r = BH.tick(1000.0, runs, OPEN, CLOSED, None, lambda *a: notes.append(a), boom, lambda *a: True, lambda *a: None, notes.append)
assert r["cleaned"] == [] and any("clean failed" in str(x) for x in notes), notes

# 5. tick: GitHub not read = nothing judged; the share alarm fires ONCE per episode and clears itself; the 60 s rate limit
runs = tempfile.mkdtemp(prefix="bh-"); al = []
alarm = lambda rule, subj, text: al.append((rule, subj, text))
none = lambda n: None
T = lambda now, issues, closed=(): BH.tick(now, runs, issues, closed, None, alarm, none, lambda *a: True, lambda *a: None)
assert T(1000, None) is None and al == []
blocked_most = [I(1, [R])] + [I(n, [R], "Blocked by: #1") for n in range(2, 8)]      # 6 of 7 blocked
assert T(1000, blocked_most) is not None and [a[0] for a in al] == ["BLOCKED-SHARE"] and "6 of 7" in al[0][2], al
assert T(1010, blocked_most) is None            # inside the minute
assert T(1100, blocked_most) is not None and len(al) == 1, al      # still the same episode
assert T(1200, [I(1, [R]), I(2, [R])]) is not None and len(al) == 1      # the share fell: it clears
assert T(1300, blocked_most) is not None and len(al) == 2, al      # a new episode, one more
assert json.loads(open(os.path.join(runs, BH.STATE), encoding="utf-8").read())["share_told"] is True
open(os.path.join(runs, BH.STATE), "w").write("{broken"); assert BH._load(__import__("pathlib").Path(runs) / BH.STATE) == {"last": 0, "share_told": False, "skip": {}}      # a bad file starts again
# the held roots, the chains and the 15 min / 24 h clocks are NOT here (stuck.py): tick raises no BLOCKER-HELD / LANES-ZERO
al.clear(); BH.tick(5000, tempfile.mkdtemp(prefix="bh-"), OPEN, CLOSED, {"at": 5000, "n": 0, "ready": 3, "held": HELD}, alarm, none, lambda *a: True, lambda *a: None)
assert [a[0] for a in al] == [] or [a[0] for a in al] == ["BLOCKED-SHARE"], al
assert BH.tick(5000, tempfile.mkdtemp(prefix="bh-"), OPEN, CLOSED, {"at": 5000, "unknown": True}, alarm, none, lambda *a: True, lambda *a: None)["roots"][0]["why"] == "manual", "an unknown working.json: the picker's holds are left out"
assert [x["why"] for x in BH.tick(5000, tempfile.mkdtemp(prefix="bh-"), OPEN, CLOSED, {"at": 5000, "held": HELD}, alarm, none, lambda *a: True, lambda *a: None)["roots"]] == ["manual", "blocked", "picker: refused"]

# 6. the ONE rule for what can block: never_blocks, and in_line = runner.blockers
assert BH.never_blocks(I(1, ["later"])) and BH.never_blocks(I(1, ["followup"])) and BH.never_blocks(I(1, [], title="Polish backlog (core): x")) and BH.never_blocks(I(1, [], title="Follow-up (runner): x"))
assert not BH.never_blocks(I(1, [R, "manual", "blocked"])) and not BH.never_blocks({"number": 1}) and BH.never_blocks({"labels": ["later"]})      # runner issues carry plain label strings
def func(path, name):
    src = open(os.path.join(HERE, path), encoding="utf-8").read(); tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == name: return n, src
    raise AssertionError(f"{name} not found in {path}")
def lift(path, name):
    n, src = func(path, name); ns = {"re": re, "BH": BH}; exec(ast.get_source_segment(src, n), ns); return ns[name]
runner_blockers, board_blockers = lift("runner.py", "blockers"), lift("../herdr/factory-board/board.py", "_blockers")
CORPUS = ["Blocked by: #1, #2", "- blocked by #3", "> Blocked by #4", "**Blocked by:** #5", "blocked by none", "Blocked bystander #6", "text Blocked by #7", "  *  Blocked by: #8 and #9",
          "\tBlocked by: #10", "BLOCKED BY #11", "x\nBlocked by: #12\nBlocked by: #13, #14\n#15", "Blocked by#16", "Blocked by: #17 (was #18)", "> - Blocked by #19", "Not blocked by #20", "Blocked by: owner/repo#21, #22", "Blocked by owner/repo#23 and #24", "Blocked by: a-b/c.d#25"]
bad = [c for c in CORPUS if not (BH.in_line(c) == runner_blockers(c) == board_blockers(c))]
assert not bad, "in_line, runner.blockers and board._blockers read different lines:\n  " + "\n  ".join(map(repr, bad))
# the picker, the board, the filing check and the live blocker read ALL use never_blocks (a text check: no import of runner or board)
for path, name in (("runner.py", "pending_nums"), ("runner.py", "blocker_open"), ("../herdr/factory-board/board.py", "_work"), ("churn.py", "overlap_blockers"), ("runner.py", "stall_counts")):      # #5068: the stall alarm's own open list too
    n, src = func(path, name)
    assert "never_blocks" in ast.get_source_segment(src, n), f"{path}: {name} does not use blocker_hygiene.never_blocks: a rolling list or a later issue could block again"
# the rolling titles are the ones the creators write
assert 'POLISH = "Polish backlog ("' in open(os.path.join(HERE, "groom.py"), encoding="utf-8").read() and 'FOLLOWUP_ROLL = "Follow-up ("' in open(os.path.join(HERE, "severity.py"), encoding="utf-8").read()
assert BH.ROLLING == ("Polish backlog (", "Follow-up (")
# the filing check (churn) no longer lets a rolling, later or held issue block the new one
import churn
opens = [I(5, [R], "edit tools/zzz.py", "a"), I(6, [R], "edit tools/zzz.py", "Polish backlog (tools): x"), I(7, ["later"], "edit tools/zzz.py"), I(8, ["manual"], "edit tools/zzz.py"), I(9, ["ready-for-human"], "edit tools/zzz.py")]
assert churn.overlap_blockers("New", "see tools/zzz.py", opens) == [5], churn.overlap_blockers("New", "see tools/zzz.py", opens)
assert churn.overlap_blockers("New", "see tools/zzz.py", [{"number": 1, "title": "x", "body": "tools/zzz.py"}]) == [1]      # a REST list without labels still works
prio = [I(11, [R, "P1"], "edit tools/zzz.py", "a"), I(12, [R, "P2"], "edit tools/zzz.py", "b"), I(13, [R, "P3"], "edit tools/zzz.py", "c"), I(14, [R], "edit tools/zzz.py", "d")]
got = {p: churn.overlap_blockers("New", "see tools/zzz.py", prio, [p, "pack"] if p else []) for p in ("P1", "P2", "P3", "")}
assert got == {"P1": [11, 14], "P2": [11, 12, 14], "P3": [11, 12, 13, 14], "": [11, 12, 13, 14]}, f"a less important task holds a more important one: {got}"

# 8. #5068 review notes
# a cross-repo reference is never a local number (in_line, strip_closed, runner.blockers and board._blockers agree, see the corpus above)
assert BH.in_line("Blocked by: owner/repo#12, #13") == [13] and S("Blocked by: owner/repo#12", 12) == ("Blocked by: owner/repo#12", [])
assert S("Blocked by #12, owner/repo#12", 12) == ("Blocked by owner/repo#12", [12]), S("Blocked by #12, owner/repo#12", 12)      # the other repo's blocker stays, whole
# a hold needs text after `Hold:` (a bare one is no reason); the picker never starts a held issue whatever its reason (ready_issues: blocked / manual / hand / later)
assert BH.broken([I(1, ["later"], "Hold:")], {}, ()) == ["#1: held with no written reason"] and BH.broken([I(1, ["later"], "Hold: 1 Jan")], {}, ()) == []
assert BH.broken([I(1, ["manual"], "x") | {"comments": [{"body": "Hold:"}]}], {}, ()) == ["#1: held with no written reason"]
# clean(): an issue read and left alone is not read again for a day, a `blocked` one is not read at all
skip = {}; L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}, 999: {"state": "MERGED"}})      # a merged PR number: never cleanable
assert BH.clean({160: [999]}, L.read, L.write, L.note, skip=skip, now=1000) == [] and L.reads == [160, 999] and skip == {160: 1000}
assert BH.clean({160: [999]}, L.read, L.write, L.note, skip=skip, now=2000) == [] and L.reads == [160, 999], "read again inside the day"
assert BH.clean({160: [999]}, L.read, L.write, L.note, skip=skip, now=1000 + BH.SKIP_S) == [] and L.reads == [160, 999, 160, 999], "not read again after the day"
runs = tempfile.mkdtemp(prefix="bh-"); L = Live({160: {"state": "OPEN", "body": "Blocked by: #999", "labels": []}, 161: {"state": "OPEN", "body": "Blocked by: #999", "labels": [{"name": "blocked"}]}, 999: {"state": "MERGED"}})
iss = [I(160, [R], "Blocked by: #999"), I(161, ["blocked"], "Blocked by: #999")]
for now in (5000, 5100, 5200): BH.tick(now, runs, iss, {999}, None, alarm, L.read, L.write, L.note)
assert L.reads == [160, 999], f"live reads per pass: {L.reads}"      # 161 (blocked label) never, 160 once for the day
assert json.loads(open(os.path.join(runs, BH.STATE), encoding="utf-8").read())["skip"] == {"160": 5000}

print("ok")
