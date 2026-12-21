"""#5056: the 21 Dec stall. (1) an issue that waits for the owner with no card gets its card made by the watchdog itself (a merge card for a PR that waits
for the merge-OK, a question card for a ready-for-human issue); (2) WAITS-NO-CARD fires after 15 min and repeats every 15 min while the issue still waits (no 24 h hold);
(3) when every pick of the runner pass is refused for over 30 min, an alarm names the refusing rule per pick.
Run: python3 tools/runner/test_5056_stall.py"""
import json, os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import nocard_fix as NF, alerts as A, board as B, reason, dot_snapshot as DS

T0 = 1_800_000_000; M = 60

# ---- 1. the card is made by the watchdog itself
LAB = {3600: ["ready-for-agent", "pack"], 4726: ["question", "ready-for-human"], 9: ["ready-for-agent"]}
PRS = {3600: 4700}
asked_pr, asked_q = [], []
out = NF.make_cards([3600, 4726, 9], labels_of=LAB.get, title_of=lambda n: f"title {n}", find_pr=PRS.get,
                    ask_pr=lambda pr: asked_pr.append(pr) or f"PR #{pr} head abc1234: merge-OK card asked",
                    ask_q=lambda n, q: asked_q.append((n, q)) or "url")
assert asked_pr == [4700], asked_pr
assert len(asked_q) == 1 and asked_q[0][0] == 4726 and "המלצה" in asked_q[0][1] and asked_q[0][1].count("המלצה") == 1 and "#4726" in asked_q[0][1] and "title 4726" in asked_q[0][1] and asked_q[0][1].startswith("QUESTION:"), asked_q
import inspect; assert "release=True" not in inspect.getsource(NF), "the auto card follows the daily round hold"
assert "held for the daily round" in NF.make_cards([4726], labels_of=LAB.get, title_of=str, find_pr=PRS.get, ask_pr=str, ask_q=lambda n, q: __import__("owner_q").Held("held"))[4726]
assert "merge-OK card asked" in out[3600] and "question card" in out[4726] and "no open PR" in out[9], out
# the watchdog's handler: parses the issues of the board text, makes the cards, and the alarm text says what was done per issue
TEXT = "WAITS-NO-CARD (board): 2 issue(s) wait for the owner but have no open question or merge card for 16 min: #3600, #4726. Action: create the card or correct the label/reason."
done = []
t = NF.handle(TEXT, make=lambda iss: done.append(iss) or {n: f"r{n}" for n in iss})
assert done == [[3600, 4726]] and "#3600: r3600" in t and "#4726: r4726" in t and t.startswith("WAITS-NO-CARD"), t
assert NF.handle("NAMES MISSING (board): x", make=lambda iss: 1 / 0) == "NAMES MISSING (board): x"     # other board texts pass unchanged
assert NF.handle(TEXT, make=lambda iss: 1 / 0).startswith("WAITS-NO-CARD"), "a failing card step never loses the alarm"

# ---- 2. the alarm fires after 15 min, and repeats are never held back while the issue waits
b = {"at": T0 + 16 * M, "no_card": {"issues": [3600], "since": T0}}
assert "#3600" in B.nocard_alarm(b), "15 min is enough"
assert B.nocard_alarm({"at": T0 + 14 * M, "no_card": {"issues": [3600], "since": T0}}) == ""
class Fake:
    def __init__(s): s.told = []
    def tell(s, t): s.told.append(t); return 0
    def inspector(s, t): return 0
    def push(s, t, silent=False): return 1
P = Path(tempfile.mkdtemp()) / "alerts.json"; f = Fake()
def go(now): return A.raise_alarm("WAITS-NO-CARD", "board", TEXT, False, now=now, path=P, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=0)
assert go(T0) == "told"
assert go(T0 + 2 * M) == "suppressed" and go(T0 + 10 * M) == "suppressed", "a repeat inside 15 min is throttled"
assert go(T0 + 16 * M) == "told" and go(T0 + 32 * M) == "told", "a repeat every 15 min while the issues still wait (never the 24 h hold)"
assert len(f.told) == 3 and all("#3600" in x for x in f.told), f.told

# ---- 3. all picks refused for over 30 min: the alarm names the rule per pick
import runner as R
R.log_line = lambda *a: None
it = lambda n: {"number": n, "labels": ["ready-for-agent", "game", "pack", "P2"], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
R.REFUSED.clear(); R.REFUSED[7] = "pr-wait"
R.pass_choice([it(6), it(7)], 0, 2, {"lanes": 2, "stop": False}, 0, lambda n: n == 6, off=lambda n: False, refuse=lambda n: n == 7)
step = R.PICK_WHY[0]
assert "#6 lock" in step and "#7 start check (pr-wait)" in step and "locked, PR waits, run cap or follow-up rule" not in step, step
assert R.PICK_REFUSED == {6: "lock (another run holds the issue)", 7: "start check (pr-wait)"}, R.PICK_REFUSED
RUNS = tempfile.mkdtemp()
DS.write_pass(RUNS, 2, 0, "x", now=T0, code="NO-START", refused=R.PICK_REFUSED)
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 20 * M, code="NO-START", refused=R.PICK_REFUSED)
assert json.loads((Path(RUNS) / "pass.json").read_text())["refused_since"] == T0, "the first all-refused pass starts the clock"
assert reason.refused_alarm(RUNS, T0 + 20 * M) == "", "under 30 min: no alarm"
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 31 * M, code="NO-START", refused=R.PICK_REFUSED)
a = reason.refused_alarm(RUNS, T0 + 31 * M)
assert a.startswith("ALL-PICKS-REFUSED") and "31 min" in a and "#6: lock (another run holds the issue)" in a and "#7: start check (pr-wait)" in a, a
DS.write_pass(RUNS, 2, 1, "x", now=T0 + 32 * M)      # a start ends the episode
assert reason.refused_alarm(RUNS, T0 + 32 * M) == "" and json.loads((Path(RUNS) / "pass.json").read_text()).get("refused_since") is None
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 33 * M, code="NO-START", refused={})      # nothing refused: no episode
assert json.loads((Path(RUNS) / "pass.json").read_text()).get("refused_since") is None
import alarm_names; assert "ALL-PICKS-REFUSED" in alarm_names.RULE_HE
print("ok #5056 owner-wait cards, WAITS-NO-CARD every 15 min, all-picks-refused alarm")
