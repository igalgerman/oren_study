"""#5068 the labels `manual` and `later` (area c of #5067). Pure: no gh, no watchdog, no runner import. Run: python3 tools/runner/test_5068_labels.py
Each rule builds a fake backlog with every case and fails with THE LIST of the broken items (issue numbers / files), not the first one.
  1. no_lane: the one source of the label names; no_lane() = manual or hand (dict labels too); system markers (rolling-list, standing).
  2. No file in tools/ tests or adds the bare literal "manual" outside no_lane.py (the list of files and lines fails the test); nothing adds `later` any more.
  3. owner_order.lane reads B from `hand` and still from `manual`.
  4. label_rules.findings: manual with no open owner card, later older than 7 days; unknown card list = no claim; markers and future plans are never findings.
  5. task_trigger.hand_pick: a ready `hand` issue nobody has goes to the executor, one at a time, priority first, never an owner step / blocked / due-dated / live owner worker."""
import ast, os, re, sys, time
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_lane as NL, label_rules as LR

TOOLS = HERE.parent
fails = []
def check(name, ok, detail=""):
    if not ok: fails.append(f"{name}: {detail}")

# ---- 1. the one source ----
check("names", NL.OWNER_STEP == "manual" and NL.HAND == "hand" and NL.NO_LANE == {"manual", "hand"} and NL.SYSTEM == {"rolling-list", "standing", "not-a-task"})
check("no_lane names", NL.no_lane(["manual"]) and NL.no_lane(["P1", "hand"]) and NL.no_lane([{"name": "hand"}]) and not NL.no_lane(["ready-for-agent", "later"]) and not NL.no_lane(None))
check("owner step vs hand", NL.is_owner_step(["manual"]) and not NL.is_owner_step(["hand"]) and NL.is_hand_work(["hand"]) and not NL.is_hand_work(["manual"]))
check("system marker", NL.system_item(["standing"]) and NL.system_item([{"name": "rolling-list"}]) and not NL.system_item(["manual", "later"]))

# ---- 2. no bare literal outside the module (the list of files fails) ----
ALLOWED = {      # file (relative to tools/) -> why the word there is not a label test
    "privacy_cleanup.py": "a dict key / tally name of the privacy plan (GitHub UI step), not a label",
    "runner/dashboard.py": "the dashboard's own bucket names (state names of the page), not a label test",
    "runner/remote.py": "the cloud lane row key `manual` (started by hand), not a label",
    "split/game_settings.py": "the list of labels a repo must have (creates them; `hand` stands next to it)",
}
def test_code(p, rel): return p.name.startswith("test_") or rel.startswith("runner/scenarios_5523/")      # #3557: the scenario files are test code too
bare = []
for p in sorted(TOOLS.rglob("*.py")):
    rel = p.relative_to(TOOLS).as_posix()
    if test_code(p, rel) or rel == "runner/no_lane.py" or "__pycache__" in rel or rel in ALLOWED: continue
    try: tree = ast.parse(p.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError): continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "manual": bare.append(f"{rel}:{node.lineno}")
check("bare literal manual", not bare, "files that test or add the bare label outside no_lane.py: " + ", ".join(bare))
adds = []         # nothing may ADD the label `later` (rolling lists carry rolling-list, over the intake cap is P3)
PAT = (r'labels\[\]=later', r'"--label", "later"', r'",later,', r'"labels\[\]": \["later"', r'"labels": \["later"\]', r"\"later\", \"creator:")
for p in sorted(TOOLS.rglob("*.py")):
    rel = p.relative_to(TOOLS).as_posix()
    if test_code(p, rel) or "__pycache__" in rel: continue
    for k, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if line.lstrip().startswith("#"): continue
        code = line.split("   # ")[0]
        if any(re.search(x, code) for x in PAT): adds.append(f"{rel}:{k}")
check("nothing adds later", not adds, "files that add the label later: " + ", ".join(adds))
import intake_cap as IC       # pure (atomic_io, creator)
big = {"total": 181, "creator_hour": {}, "class": {"machine": 0, "agent": 181, "owner": 0}, "creator": {}}
d = IC.decide("agent", "Make the menu nicer", "just nicer", [], big, "on")
check("intake over the cap = P3", d["action"] == "low", d)

# ---- 3. owner_order.lane ----
import owner_order as OO
OL = lambda *l: OO.lane(["owner-order", *l])
check("owner_order.lane", OL("hand") == "B" and OL("manual") == "B" and OL("review") == "A" and OL("pack") == "C" and OL("core") == "C", (OL("hand"), OL("manual")))

# ---- 4. findings ----
NOW = time.mktime(time.strptime("2026-12-21 20:00", "%Y-%m-%d %H:%M"))
D = 86400
def I(n, labels, body="", state="OPEN"): return {"number": n, "state": state, "labels": [{"name": l} if n % 2 else l for l in labels], "body": body, "title": f"t{n}"}
backlog = [
    I(1, ["manual"]),                                                     # BAD: owner step, no card
    I(2, ["manual"]),                                                     # fine: has a card
    I(3, ["manual", "hand"]),                                             # fine: hand work is not an owner step
    I(4, ["manual", "in-progress", "owner-worker"]),                      # fine: a live owner worker (older mark)
    I(5, ["manual", "standing"]),                                         # fine: a pinned mailbox
    I(6, ["later"]),                                                      # BAD: 8 days, no date
    I(7, ["later"]),                                                      # fine: 3 days
    I(8, ["later"], "Parked until 2027-01-05: waits for the owner's own timing"),   # fine: a true future plan with a date
    I(9, ["later"], "Trigger: after the cutover (#796)"),                 # fine: a trigger
    I(10, ["later"], "Parked until 2026-12-01"),                          # BAD: the date passed
    I(11, ["later", "rolling-list"]),                                     # fine: a rolling list
    I(12, ["manual"], state="CLOSED"),                                    # fine: closed
    I(13, ["manual", "later"]),                                           # BAD twice: no card, and old
    I(14, ["ready-for-agent"]),                                           # fine: nothing
]
since = {(6, "later"): NOW - 8 * D, (7, "later"): NOW - 3 * D, (8, "later"): NOW - 30 * D, (9, "later"): NOW - 30 * D, (10, "later"): NOW - 30 * D, (11, "later"): NOW - 30 * D, (13, "later"): NOW - 9 * D}
cards = {2, 4}
got = LR.findings(backlog, cards, NOW, since)
want = [(1, "manual_no_card"), (6, "later_old"), (10, "later_old"), (13, "later_old"), (13, "manual_no_card")]
check("findings", sorted((f["n"], f["rule"]) for f in got) == sorted(want), f"got {[(f['n'], f['rule']) for f in got]}, want {want}")
check("each finding says why", all(f["reason"] and set(f) == {"n", "rule", "reason"} for f in got), got)
nc = LR.findings(backlog, None, NOW, since)
check("unknown card list = no claim", [f["n"] for f in nc if f["rule"] == "manual_no_card"] == [], nc)
check("later still found without cards", sorted(f["n"] for f in nc) == [6, 10, 13], nc)
check("no label time = just put on", LR.findings([I(20, ["later"])], set(), NOW, {}) == [], "a later label with no known time is taken as new")
check("a dated owner step (Due in the future) waits for its date: no manual claim (22 Dec, #3706)", LR.findings([I(30, ["manual"], "Due: 2027-01-01 10:00\nOwner: lower the limit")], set(), NOW, {}) == [])
check("its date passed with no card: the claim comes", [f["rule"] for f in LR.findings([I(31, ["manual"], "Due: 2026-12-01")], set(), NOW, {})] == ["manual_no_card"])
check("a manual step with a Trigger line waits for it", LR.findings([I(32, ["manual"], "Trigger: when the vendor answers")], set(), NOW, {}) == [])
check("the limit is configurable", [f["n"] for f in LR.findings([I(21, ["later"])], set(), NOW, {(21, "later"): NOW - 2 * D}, later_days=1)] == [21])
check("open_cards", LR.open_cards([{"issue": 2}, {"issue": None}, {"key": "x"}], [7]) == {2, 7} and LR.open_cards(None, [7]) is None and LR.open_cards([], None) is None)
st = LR.first_seen({"1|manual": 5, "99|later": 6}, [I(1, ["manual"]), I(6, ["later", "P1"])], NOW)
check("first_seen keeps the first time and drops gone labels", st == {"1|manual": 5, f"6|later": NOW}, st)

# ---- 5. hand_pick (the executor gets a ready hand issue nobody has) ----
import task_trigger as TT
H0 = NOW
def HI(n, labels, body="plain", state="OPEN"): return {"number": n, "state": state, "title": f"h{n}", "body": body, "labels": labels}
base = [HI(20, ["hand", "ready-for-agent"], "Due: 2026-12-24 10:00\n"), HI(21, ["hand", "ready-for-agent", "P2"]), HI(22, ["hand", "ready-for-agent", "P1"]),
        HI(23, ["manual", "ready-for-agent"]), HI(24, ["hand", "ready-for-agent"], "Blocked by: #22"), HI(25, ["hand"]), HI(26, ["hand", "ready-for-agent", "in-progress"]),
        HI(27, ["hand", "ready-for-agent", "blocked"]), HI(28, ["hand", "ready-for-agent"]), HI(29, ["hand", "ready-for-agent", "owner-worker"])]
sa = {}
pick = TT.hand_pick(base, sa, H0, workers={28})
check("hand_pick: P1 first", pick and pick[0] == 22 and "#22" in pick[1], pick)
sa = {"hand": {"22": H0}}
check("hand_pick: gap", TT.hand_pick(base, sa, H0 + 60) is None)
check("hand_pick: one at a time", TT.hand_pick(base, sa, H0 + 3600) is None, "22 is still open")
base[2]["state"] = "CLOSED"
pick = TT.hand_pick(base, sa, H0 + 3600)
check("hand_pick: next after the last closed", pick and pick[0] in (21, 24), pick)     # 24's blocker is closed now; 21 first (lower number, same priority)
check("hand_pick: lowest number at equal priority", pick and pick[0] == 21, pick)
sb = {"hand": {"21": H0, "22": H0}}
check("hand_pick: stuck one does not block for ever", TT.hand_pick([HI(21, ["hand"]), HI(31, ["hand", "ready-for-agent"])], sb, H0 + 13 * 3600)[0] == 31)
check("hand_pick: nothing eligible", TT.hand_pick([HI(23, ["manual", "ready-for-agent"]), HI(25, ["hand"])], {}, H0) is None)
check("hand_pick: each issue once", TT.hand_pick([HI(21, ["hand", "ready-for-agent"])], {"hand": {"21": H0 - 90 * D}}, H0) is None)

print("test_5068_labels: " + ("OK" if not fails else f"{len(fails)} FAILED"))
if fails:
    for f in fails: print("  FAIL", f)
    sys.exit(1)
