"""#4343 part 1E: the daily owner summary, the undo and the 09:00 alarm. Run: python3 tools/runner/test_hygiene_summary.py
Test chat only: the sender is injected, owner_push.send is replaced by a trap, and the real default raises under OREN_TEST."""
import calendar, json, os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
os.environ["PRIVATE_NAMES"] = "Zivo,זיבו"                  # invented dummy name, not the real one
os.environ.pop("HYGIENE_OWNER_SUMMARY", None)
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import hygiene_log as L, hygiene_summary as S, owner_push, name_guard

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

trap = []
owner_push.send = lambda *a, **k: trap.append(a) or 1       # the real owner channel: any call is a failure (asserted at the end)

def il(h, m, d=16): return calendar.timegm((2026, 12, d, h, m, 0)) - 2 * 3600     # Israel time in December = UTC+2
NOW = il(7, 50)
tmp = lambda: Path(tempfile.mkdtemp(prefix="hyg-"))

def fill(path, specs, now=NOW - 3600):
    """specs: (kind, issue, title, why, undo, owner_task)"""
    for i, (k, n, t, w, u, o) in enumerate(specs):
        L.log_action(k, n, "test", w, u, now=now + i, path=path, owner_task=o, title=t)

# ---- one log line carries a title; markers are ignored by the action list ----
d = tmp(); lp = d / L.NAME
fill(lp, [("close", 10, "Deploy failed alarm", "the site is up since", {"labels": ["bug", "P2"]}, False),
          ("fold", 11, "Watchdog loop too slow", "three copies", {"members": [21, 22]}, False),
          ("rewrite", 12, "Panel shows the lane count", "unclear point", {"body": "OLD BODY"}, False),
          ("label", 13, "Console leftovers", "wrong lane", {"labels": ["core"]}, False),
          ("close", 14, "Show how many workers run", "merged covers all points", {"labels": ["ui"]}, True)])
ents = L.read(0, lp)
check("title stored", ents[0]["title"] == "Deploy failed alarm", ents[0])
check("owner_task stored", ents[-1]["owner_task"] is True)

# ---- order, numbering, Hebrew lines ----
board = {"open": 330, "new": 92, "machine": 21, "cap": 30, "closed": 87, "merged": 60}
waste = {"started": 3, "closed_no_change": 9, "third_round": 4}
lines = S.build(ents, board, waste, NOW, question={"text": "להסתיר את ציר הזמן בטלפון?", "more": 2}, alarms=["תקרת המשימות של המכונה הגיעה"])
check("board first", lines[0].startswith("לוח:") and "330" in lines[0] and "21 מתוך 30" in lines[0], lines[0])
check("waste second", lines[1].startswith("בזבוז:") and "3" in lines[1] and "0" in lines[1], lines[1])
fac, own = lines[2:6], lines[6:7]
check("4 factory then 1 own", len(lines) == 2 + 5 + 2 and all(re.match(r"\d+\. ", l) for l in lines[2:7]), lines)
check("factory numbers 1-4 by kind", [l.split(".")[0] for l in fac] == ["1", "2", "3", "4"] and fac[0].startswith("1. נסגרה"), fac)
check("every line has its undo N", all(f"undo {l.split('.')[0]}" in l for l in lines[2:7]), lines)
check("owner line is number 5, named by title with the number after", lines[6].startswith("5. במשימה שלך:") and lines[6].index("Show how many") < lines[6].index("#14"), lines[6])
check("question then alarm last", lines[-2].startswith("שאלה אחת:") and "2" in lines[-2] and lines[-1].startswith("התראה:"), lines[-2:])
check("task named by title before its number", all(l.index('"') < l.index("#") for l in lines[2:7]))

# ---- no more than one question; empty question / alarms are left out ----
l2 = S.build(ents, board, waste, NOW)
check("no question, no alarm lines", len(l2) == 7 and not any(x.startswith(("שאלה", "התראה")) for x in l2), l2)

# ---- empty day: one line ----
check("empty day one line", S.build([], board, waste, NOW) == ["אין שינויים; 330 פתוחות."], S.build([], board, waste, NOW))
check("empty day no board", S.build([], None, None, NOW) == ["אין שינויים."])
check("marker lines are not actions", S.build([{"immune": 5, "ts": 1}], board, None, NOW) == ["אין שינויים; 330 פתוחות."])

# ---- 25 lines: grouped by kind, the owner's own never grouped, every action keeps number and undo ----
big = []
for i in range(30): big.append({"id": f"c{i}", "ts": NOW - 5000 + i, "kind": "close", "issue": 100 + i, "why": "w", "title": f"Close me {i}", "owner_task": False, "undo": {}})
for i in range(6): big.append({"id": f"r{i}", "ts": NOW - 4000 + i, "kind": "rewrite", "issue": 200 + i, "why": "w", "title": f"Rewrite me {i}", "owner_task": False, "undo": {}})
for i in range(3): big.append({"id": f"o{i}", "ts": NOW - 3000 + i, "kind": "close", "issue": 300 + i, "why": "w", "title": f"My own {i}", "owner_task": True, "undo": {}})
g = S.build(big, board, waste, NOW, question="q?", alarms=["a"])
check("grouped to at most 25 lines", len(g) <= 25, len(g))
check("grouped by kind with a count and a range", any("30 סגירות" in l and l.startswith("1-30.") for l in g) and any("6 ניסוחים" in l and l.startswith("31-36.") for l in g), g)
check("owner lines each present with their number and undo", [l for l in g if "במשימה שלך" in l and l.startswith(("37.", "38.", "39."))] != [] and sum("במשימה שלך" in l for l in g) == 3, g)
check("the group line points to the full list", all(S.FULL_LIST in l for l in g if "מאותו" in l or "במשימות המפעל" in l), g)
fl = S.full_list(big).splitlines()
check("full list keeps every action, number and undo", len(fl) == 39 and all(f"undo {i + 1}." in fl[i] for i in range(39)), (len(fl), fl[:2]))
nums = S.number(big)
check("numbers are the same each time", [n for n, _ in nums] == list(range(1, 40)) and S.number(list(reversed(big))) == nums)
exactly = [{"id": f"c{i}", "ts": NOW - i, "kind": "close", "issue": 100 + i, "why": "w", "title": f"T{i}", "owner_task": False, "undo": {}} for i in range(21)]
check("23 lines + 2 stays single lines (25)", len(S.build(exactly, board, waste, NOW, alarms=["a", "b"])) == 25)
check("one over 25 is grouped", len(S.build(exactly, board, waste, NOW, alarms=["a", "b", "c"])) < 25)

# ---- privacy: the kid's name, a secret, via the name scrub ----
priv = [{"id": "p1", "ts": NOW - 10, "kind": "close", "issue": 7, "why": "Zivo asked; זיבו token ghp_" + "a" * 30, "title": "Mission of Zivo", "owner_task": False, "undo": {}}]
txt = "\n".join(S.build(priv, board, waste, NOW, question="שאלה על זיבו", alarms=["Zivo alarm"])) + S.full_list(priv)
forms = name_guard.known_forms(names=["Zivo", "זיבו"])
check("no name in the summary", "Zivo" not in txt and "זיבו" not in txt and not any(f in txt for f in forms[0] + forms[1]), txt)
check("no secret in the summary", "ghp_" not in txt, txt)
lp2 = tmp() / L.NAME
L.log_action("close", 8, "t", "Zivo played all night", {"x": "זיבו"}, path=lp2, title="About Zivo")
raw = lp2.read_text(encoding="utf-8")
check("the log itself scrubs the name", "Zivo" not in raw and "זיבו" not in raw, raw)

# ---- sending: injected only; state; once a day ----
runs = tmp(); got = []
sender = lambda t: got.append(t) or 1
check("before 07:45 nothing", S.tick(il(7, 30), runs, entries=ents, board=board, send=sender) is None and not got)
r = S.tick(il(7, 46), runs, entries=ents, board=board, waste=waste, send=sender, path=d / L.NAME)
check("sent at 07:46", r and len(got) == 1 and got[0].splitlines()[0].startswith("לוח:"), got)
check("state written", json.loads((runs / S.STATE).read_text(encoding="utf-8"))["day"] == "2026-12-16")
check("once a day", S.tick(il(8, 30), runs, entries=ents, board=board, send=sender) is None and len(got) == 1)
check("next day again", S.tick(il(7, 50, 17), runs, entries=[], board=board, send=sender) == ["אין שינויים; 330 פתוחות."] and len(got) == 2)
check("one-line day text", got[1] == "אין שינויים; 330 פתוחות.", got[1])

# ---- the switch ----
runs_off = tmp(); got_off = []
os.environ["HYGIENE_OWNER_SUMMARY"] = "off"
check("switch off: nothing", S.tick(il(10, 0), runs_off, entries=ents, send=lambda t: got_off.append(t) or 1, alarm=lambda t: got_off.append(t)) is None and not got_off)
os.environ.pop("HYGIENE_OWNER_SUMMARY")

# ---- 09:00 alarm ----
runs3 = tmp(); al = []
fail_send = lambda t: 0
check("failed send before 09:00: no alarm", S.tick(il(8, 59), runs3, entries=ents, board=board, send=fail_send, alarm=al.append) is None and not al)
check("not sent by 09:00: one HYGIENE alarm", S.tick(il(9, 15), runs3, entries=ents, board=board, send=fail_send, alarm=al.append) is None and len(al) == 1 and al[0].startswith("HYGIENE"), al)
S.tick(il(9, 31), runs3, entries=ents, board=board, send=fail_send, alarm=al.append)
check("the alarm is raised once a day", len(al) == 1, al)
check("a send that raises is no crash", S.tick(il(9, 20), tmp(), entries=ents, send=lambda t: 1 / 0, alarm=al.append) is None and len(al) == 2)
runs4 = tmp(); al4 = []
S.tick(il(7, 45), runs4, entries=ents, board=board, send=sender, alarm=al4.append)
check("sent in time: no alarm", not al4 and S.tick(il(9, 30), runs4, entries=ents, send=sender, alarm=al4.append) is None and not al4)
runs5 = tmp(); al5 = []
S.tick(il(9, 30), runs5, entries=ents, board=board, send=sender, alarm=al5.append)
check("sent late: one alarm says late", len(al5) == 1 and "late" in al5[0], al5)
check("alarm text passes the scrub", S.tick(il(9, 0), tmp(), entries=ents, send=fail_send, alarm=lambda t: al.append(t), names=["HYGIENE"]) is None and "הילד" not in al[-1] and "the kid" in al[-1], al[-1])

# ---- test chat only: the real path is shut under OREN_TEST ----
check("no injected send under OREN_TEST: skipped", S.tick(il(8, 0), tmp(), entries=ents) is None)
try: S.real_send("x"); check("real send refused in a test", False)
except S.RealChannelInTest: pass
try: S.tick(il(8, 0), tmp(), entries=ents, send=S.real_send); check("tick with the real sender fails the test", False)
except S.RealChannelInTest: pass
check("owner_push.send never called", not trap, trap)

# ---- undo ----
class Gh:
    def __init__(self, labels=("bug",), fail=()): self.calls, self.labels, self.fail = [], set(labels), fail
    def __call__(self, argv, input=None):
        self.calls.append((list(argv), input))
        if argv[:2] == ["issue", "view"]: return 0, "\n".join(sorted(self.labels))
        if argv[1] in self.fail: return 1, "boom"
        return 0, ""
def an(kind, undo, **kw): return {"id": f"1-{kind}", "ts": 1, "kind": kind, "issue": 42, "title": "T", "undo": undo, **kw}

up = tmp() / L.NAME
g1 = Gh(labels=("bug",))
ok, msg = S.undo(an("close", {"labels": ["bug", "P2"]}), g1, path=up, now=5)
check("close: reopen then restore labels", ok and g1.calls[0][0] == ["issue", "reopen", "42"] and ["issue", "edit", "42", "--add-label", "P2"] in [c[0] for c in g1.calls], g1.calls)
check("undone issue is immune", L.immune(up) == {42}, L.read(0, up))
check("undone marker written", any(x.get("undone") == "1-close" for x in L.read(0, up)))
check("immune marker is not an action", S.actions(L.read(0, up)) == [])
g2 = Gh(); ok, _ = S.undo(an("rewrite", {"body": "OLD BODY"}), g2, path=up)
check("rewrite: old body restored", ok and g2.calls == [(["issue", "edit", "42", "--body-file", "-"], "OLD BODY")], g2.calls)
g3 = Gh(labels=("bug", "later")); ok, _ = S.undo(an("label", {"labels": ["bug", "core"]}), g3, path=up)
cs = [c[0] for c in g3.calls]
check("label: old labels restored exactly", ok and ["issue", "edit", "42", "--add-label", "core"] in cs and ["issue", "edit", "42", "--remove-label", "later"] in cs, cs)
g4 = Gh(); ok, _ = S.undo(an("fold", {"members": [21, 22]}), g4, path=up)
check("fold: members reopened", ok and [c[0][2] for c in g4.calls] == ["21", "22"], g4.calls)
up2 = tmp() / L.NAME
ok, msg = S.undo(an("close", {}), Gh(fail=("reopen",)), path=up2)
check("failed gh: not undone, not immune", not ok and not L.immune(up2) and not up2.exists(), msg)
check("rewrite without the old body: refused", S.undo(an("rewrite", {}), Gh(), path=up2)[0] is False)
check("split: no script undo", S.undo(an("split", {}), Gh(), path=up2)[0] is False)
check("a broken entry never raises", S.undo({"kind": "close"}, Gh(), path=up2)[0] is False)

# ---- "undo <number>" finds the log entry again ----
e5 = S.undo_for(5, "2026-12-16", runs, d / L.NAME)
check("undo_for number -> entry (owner line)", e5 and e5["issue"] == 14 and e5["owner_task"], e5)
e1 = S.undo_for(1, "2026-12-16", runs, d / L.NAME)
check("undo_for number 1", e1 and e1["issue"] == 10, e1)
e1b = S.undo_for(1, runs=runs4, path=d / L.NAME)
check("undo_for default day = the last day sent", e1b and e1b["issue"] == 10, e1b)
check("undo_for unknown number or day", S.undo_for(99, "2026-12-16", runs, d / L.NAME) is None and S.undo_for(1, "2020-01-01", runs, d / L.NAME) is None)
g5 = Gh(labels=()); ok, _ = S.undo(e1, g5, path=d / L.NAME)
check("undo of a numbered line works end to end", ok and 10 in L.immune(d / L.NAME) and ["issue", "reopen", "10"] in [c[0] for c in g5.calls], g5.calls)

# a failed send is not retried on every tick: it waits 15 minutes
runs5 = tmp(); tries = []
S.tick(il(8, 0), runs5, entries=ents, board=board, send=lambda t: tries.append(t) or 0)
S.tick(il(8, 5), runs5, entries=ents, board=board, send=lambda t: tries.append(t) or 0)
check("a failed send waits 15 minutes before the next try", len(tries) == 1, tries)
S.tick(il(8, 20), runs5, entries=ents, board=board, send=lambda t: tries.append(t) or 0)
check("and then tries again", len(tries) == 2, tries)

# ---- undo on the entries the real producers write (parked, fold_followups, crash, alarm text, diagnosis)
import parked as PK
class G2:
    def __init__(s): s.calls = []
    def __call__(s, argv, input=None):
        s.calls.append(argv); return (0, '{"labels":[]}') if argv[:2] == ["issue", "view"] else (0, "")
prod = [
    {"id": "p1", "kind": "close", "issue": 5, "source": "parked", "undo": {"reopen": 5, "old_body": "OLD", "members": [1, 2]}},
    {"id": "p2", "kind": "rewrite", "issue": 6, "source": "parked", "undo": {"old_body": "OLD6"}},
    {"id": "p3", "kind": "fold", "issue": 7, "source": "fold_followups", "undo": {"reopen": 7, "rolling": 9, "created": False, "rolling_old_body": "R"}},
    {"id": "p4", "kind": "fold", "issue": 8, "source": "crash_issue", "undo": {"comment_on": 8}},
    {"id": "p5", "kind": "fold", "issue": 11, "source": "alarm_text", "undo": {"comment_on": 11}},
    {"id": "p6", "kind": "hold", "issue": 0, "source": "alarm_text", "undo": {"key": "k"}},
    {"id": "p7", "kind": "fold", "issue": 12, "source": "diagnosis_rule", "undo": {"comment": "x"}},
    {"id": "p8", "kind": "fold", "issue": 13, "source": "health_act", "undo": {"issue": 13, "metric": "m"}},
]
for e in prod:
    g = G2(); ok, msg = S.undo(e, g, path=Path(tempfile.mkdtemp()) / L.NAME)
    check(f"undo works on the {e['source']} {e['kind']} entry", ok, (msg, g.calls))
gn = G2(); okn, _ = S.undo({"id": "p9", "kind": "fold", "issue": 14, "source": "parked", "undo": {"notes": ["a"]}}, gn, path=Path(tempfile.mkdtemp()) / L.NAME)
check("a fold that restored nothing (dropped polish notes) is not reported as undone", okn is False and not gn.calls)
g = G2(); S.undo(prod[2], g, path=Path(tempfile.mkdtemp()) / L.NAME)
check("fold_followups undo reopens the old issue and restores the rolling body", ["issue", "reopen", "7"] in g.calls and any(c[:3] == ["issue", "edit", "9"] for c in g.calls), g.calls)

# ---- the watchdog wiring: one separate line, never raises ----
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
check("watchdog calls the tick on its own line", len(re.findall(r"^\s+try: import hygiene_summary(?:, world_map)?; hygiene_summary\.tick\(", wd, re.M)) == 1)
check("the real send is only in real_send", len(re.findall(r"owner_push", (HERE / "hygiene_summary.py").read_text(encoding="utf-8"))) <= 4)

if fails:
    print("FAIL:\n" + "\n".join(" - " + f for f in fails)); sys.exit(1)
print("hygiene_summary: ok")
