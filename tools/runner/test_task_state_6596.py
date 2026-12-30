"""#6596: one pure function gives every open task exactly one of the nine states of GLOSSARY.md "Names the owner sees", the first line that fits;
the board, the console status card and the topics table read it; Hebrew text to the owner uses the glossary's names."""
import io, os, re, sys, tokenize
from pathlib import Path
os.environ["OREN_TEST"] = "1"      # before any runner module (#test_watchdog_guard)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import task_state as TS
import console_state as CS
import topics as T

ROOT = HERE.parent.parent
NOW = 1_800_000_000

def issue(n, labels=(), body="", title=None, state="OPEN"):
    return {"number": n, "title": title or f"task {n}", "body": body, "state": state, "labels": [{"name": l} for l in labels]}

def states(issues, prs=(), **kw):
    f = TS.facts(issues, list(prs), now=NOW, **kw)
    return {i["number"]: TS.of(i, f) for i in issues}

# the nine names of the glossary, in its order (the table is the source)
table = (ROOT / "GLOSSARY.md").read_text(encoding="utf-8").split("### State of a task")[1].split("### ")[0]
assert [TS.NAMES[k] for k in TS.STATES] == re.findall(r"(?m)^\| \*\*(.+?)\*\* \|", table)
assert len(TS.STATES) == 9

# ---- one task per state ----
MERGED = {"number": 40, "headRefName": "lane/4", "state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z"}
OPEN_PR = {"number": 50, "headRefName": "lane/5", "state": "OPEN"}
one = [issue(1, ["in-progress"]), issue(2, ["ready-for-human"]), issue(3, ["needs-orchestrator", "blocked"]),
       issue(4, ["later", "blocked"], "Due: 2030-01-01 09:00"), issue(5, ["blocked"]), issue(6, ["blocked"], "Blocked by: #7"),
       issue(7, ["ready-for-agent"]), issue(8, ["needs-triage"]), issue(9, ["later"])]
got = states(one, [MERGED, OPEN_PR])
assert [got[n][0] for n in range(1, 10)] == list(TS.STATES), got
counts = TS.count(one, TS.facts(one, [MERGED, OPEN_PR], now=NOW))
assert sum(counts.values()) == len(one) and set(counts) == set(TS.STATES)

# ---- a task that fits two takes the first line; a task that fits none is not sorted, so the states add up ----
two = [issue(1, ["needs-orchestrator"], "Blocked by: #2"), issue(2, ["ready-for-agent"])]
assert states(two)[1][0] == "stuck"
assert states([issue(1, ["blocked"])])[1][0] == "unsorted"      # the label `blocked` alone is not the state Blocked
assert states([issue(1, ["ready-for-human"])], cards=set())[1][0] == "unsorted"      # no card, no set day
assert states([issue(1, ["ready-for-human"], "Due: 2030-01-01 09:00")], cards=set())[1][0] == "waits_for_you"
assert states([issue(1, ["manual"])], cards={1})[1][0] == "waits_for_you"
assert states([issue(1, ["waiting-owner"])], cards=set())[1][0] == "waits_for_you"      # #6594's label
assert states([issue(1, ["stuck"])])[1][0] == "stuck" and states([issue(1, ["verifying"])])[1][0] == "verifying"

# ---- blocked only with an open blocker, named by number ----
k, why = states([issue(1, ["blocked"], "Blocked by: #2"), issue(2, ["ready-for-agent"])])[1]
assert k == "blocked" and "#2" in why
assert states([issue(1, ["blocked"], "Blocked by: #99")])[1][0] != "blocked"      # the blocker is closed
k, why = states([issue(1, ["blocked", "auto-wait"], "Waits for #2: same file tools/a.py (auto)"), issue(2, ["in-progress"])])[1]
assert k == "blocked" and "#2" in why and "tools/a.py" in why

# ---- verifying: merged code and only a reading left; `later` with merged code too ----
for labels, body in ((["blocked"], "Due: 2030-01-01 09:00"), (["later"], ""), (["blocked"], "Waits for: a live reading")):
    assert states([issue(4, labels, body)], [MERGED])[4][0] == "verifying", (labels, body)
assert states([issue(4, ["later"])])[4][0] == "parked"      # `later` with no merged code stays set aside

# ---- the merged PR has left the cache's 100 PRs: the lasting record and the lane line's `due` hold still say merged ----
ev = lambda ts, kind, n=4: {"ts": ts, "issue": n, "event": kind}
waits = issue(4, ["blocked"], "Due: 2030-01-01 09:00")
merged = ev(NOW - 90000, "merged")
rec = TS.merged_record([ev(NOW - 99000, "start"), merged, ev(NOW - 89900, "reopen"), ev(NOW - 89000, "deployed")])
assert rec == {4}      # the runner's own reopen minutes after the merge is none
assert states([waits], record=rec)[4][0] == "verifying"
assert states([issue(4, ["later"])], record=rec)[4][0] == "verifying"
assert states([waits], held={"due": [4]})[4][0] == "verifying"
assert states([waits])[4][0] == "unsorted"      # nothing says merged
for later in ("reopen", "start", "resolve", "retry"):
    assert TS.merged_record([merged, ev(NOW - 100, later)]) == set(), later
assert TS.merged_record([ev(NOW - 99000, "reopen"), merged, ev(NOW, "merged", 5)]) == {4, 5} and TS.merged_record(None) == set()
assert CS.build([waits], [], now=NOW, record=rec)["states"] == {"verifying": 1}
assert T.build_topics({"open": [issue(4, ["blocked"], "Due: 2030-01-01 09:00", title="Eps: e")], "closed": [], "prs": []}, [], NOW,
                      {"default": "game", "project": {"game": {"repo": "o/g", "kind": "game"}}}, record=rec)[0][0]["status"] == "באימות"
sys.path.insert(0, str(ROOT / "tools/herdr/factory-board"))
import board as B
w, part = B._work({"open": [waits], "open_complete": True, "prs": []}, set(), None, None, now=NOW, record=rec)
assert part[4] == "verifying", part

# ---- merging: an open PR; a finished run that waits for its merge ----
assert states([issue(5, ["blocked"], "Blocked by: #6"), issue(6)], [OPEN_PR])[5][0] == "merging"
assert states([issue(5, ["in-progress"])], [OPEN_PR], working=set())[5][0] == "merging"
assert states([issue(5, ["in-progress"])], working=set())[5][0] == "merging"
assert states([issue(5, ["in-progress"])], [OPEN_PR], working={5})[5][0] == "working"

# ---- stuck: a guard refusal, a failed run, a due decision ----
assert states([issue(1, ["ready-for-agent"])], held={"guard": [1]})[1][0] == "stuck"
assert states([issue(1, ["ready-for-agent"])], held={"stopped": [1]})[1][0] == "stuck"
# merged code that waits for its reading day is not stuck because the orchestrator takes the reading; when the day is here, or it is marked stuck, it is
assert states([issue(1, ["verifying", "needs-orchestrator"], "Due: 2030-01-01 09:00")])[1][0] == "verifying"
assert states([issue(1, ["verifying", "needs-orchestrator"], "Due: 2020-01-01 09:00")])[1][0] == "stuck"
assert states([issue(1, ["verifying", "needs-orchestrator"])])[1][0] == "stuck"
assert states([issue(1, ["verifying", "stuck"], "Due: 2030-01-01 09:00")])[1][0] == "stuck"
assert states([issue(1, ["later"], "Due: 2020-01-01 09:00")])[1][0] == "stuck"
assert states([issue(1, ["blocked"], "Hold: the guard refused it")])[1][0] == "stuck"

# ---- a full limit stays ready, with the limit as the reason ----
for kind in ("core", "run_cap", "factory", "day", "same_file"):
    k, why = states([issue(1, ["ready-for-agent"])], held={kind: [1]}, ready=set())[1]
    assert k == "can_start" and why != states([issue(1, ["ready-for-agent"])])[1][1], kind
for line in ("Waits for a core slot (auto)", "Waits for room under a run cap (auto)"):
    k, why = states([issue(1, ["blocked", "auto-wait"], line)])[1]
    assert k == "can_start" and why, line

# ---- the console status card: the count of each state that is not zero is in the pushed state ----
s = CS.build(one, [MERGED, OPEN_PR], now=NOW)
assert s["states"] == {k: 1 for k in TS.STATES}, s["states"]
assert s["blocked"] == 1      # the open-blocker count, never the label count
s = CS.build([issue(1, ["ready-for-agent"])], [], now=NOW)
assert s["states"] == {"can_start": 1}
# the board's own answer wins where it has one (same state on the two screens)
assert CS.build(one, [], now=NOW, known={1: "stuck"})["states"]["stuck"] >= 2

# ---- the topics table says the same words ----
reg = {"default": "game", "project": {"game": {"repo": "o/g", "kind": "game"}}}
c = {"open": [issue(1, ["needs-orchestrator"], title="Alpha: a"), issue(2, ["blocked"], "Blocked by: #1", title="Beta: b"),
              issue(3, ["ready-for-agent"], title="Gamma: c"), issue(4, ["in-progress"], title="Delta: d")], "closed": [], "prs": []}
rows = {r["title"]: r for r in T.build_topics(c, [], NOW, reg)[0]}
assert {k: v["status"] for k, v in rows.items()} == {"Alpha": "תקועה", "Beta": "חסומה", "Gamma": "מוכנה", "Delta": "רצה"}, rows

# ---- Hebrew to the owner: no orchestrator synonym, no bare "נתיב", "השומר" is only the command guard ----
FILES = ["tools/console/console_page.html", "tools/herdr/factory-board/board.py", "tools/herdr/factory-board/board.js",
         "tools/console/console_part.js", "tools/runner/console_state.py", "tools/runner/console_now.py", "tools/runner/topics.py",
         "tools/runner/task_state.py"]
BAD = re.compile(r"אורקסטרטור|מתזמר|המתאם|(?<![א-ת])[והבלמשכ]{0,3}נתיב(?:ים)?(?![א-ת])|השומר(?! סירב)")
bad = [f"{f}:{n}: {m[0]}" for f in FILES for n, line in enumerate((ROOT / f).read_text(encoding="utf-8").splitlines(), 1) for m in BAD.finditer(line)]
assert not bad, "\n".join(bad)
gl = (ROOT / "GLOSSARY.md").read_text(encoding="utf-8")
assert "`later` with merged code" in table and "**המבצע**" in gl and "**המשגיח**" in gl and "לא מוינה" in table
print("ok test_task_state_6596")
