"""#5068 (i): a task that blocks others is ordered by what it blocks (unblock_priority.py). A fake backlog with one task per case; fails with the LIST of wrong priorities.
Pure (no runner, no GitHub). Run: python3 tools/runner/test_5068_unblock_priority.py"""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import no_lane as NL, runner_rungs as RR, unblock_priority as UP
R = "ready-for-agent"

def T(n, prio, by="", *labels): return {"number": n, "labels": [x for x in (prio, *labels) if x], "body": f"Blocked by: {by}\ntext" if by else "text", "createdAt": f"2026-12-{n % 28 + 1:02d}", "title": f"t{n}"}
BACKLOG = [
    T(1, "P3", "", R), T(2, "P1", "#1"),                                                     # blocks a P1 -> P1
    T(3, "P3", "", R), T(4, "P3", "#3"), T(5, "P1", "#4"),                                   # through a chain: both 3 and 4 -> P1
    T(6, "P3", "", R), T(7, "P3", "#6"), T(8, "P3", "#6"), T(9, "P3", "#6"),                  # 3 tasks wait: one level up, P2
    T(10, "P3", "", R), T(11, "P2", "#10"), T(12, "P3", "#10"), T(13, "P3", "#10"),           # inherits P2, and 3 wait -> P1
    T(14, "P2", "", R), T(15, "P0", "#14"),                                                  # blocks a P0 -> P1, never P0
    T(16, "P0", "", R), T(17, "P1", "#16"),                                                  # its own P0 stays
    T(18, "P1", "", R), T(19, "P3", "#18"), T(20, "P3", "#18"), T(21, "P3", "#18"),           # P1 with 3 waiting stays P1
    T(22, "P3", "", R), T(23, "P3", "#22"), T(24, "P3", "#22"),                              # only 2 wait: no change
    T(25, "P1", "", R), T(26, "P3", "#25"),                                                  # a less urgent task never lowers it
    T(27, "P3", "", NL.OWNER_STEP), T(28, "P1", "#27"),                                      # the owner's step: a card, no raise
    T(29, "P3", "", R), T(30, "P1", "#29"),                                                  # an open owner card (cards): no raise
    T(31, "P3", "", R), T(32, "P1", "#31", "later"),                                         # a future plan raises nothing
    T(33, "P3", "", "followup"), T(34, "P1", "#33"),                                         # a rolling list blocks nothing
    T(35, "P3", "#36"), T(36, "P3", "#35"), T(37, "P1", "#36"),                              # a cycle ends, both are raised by 37
    T(38, "P3", "#38", R),                                                                   # blocks itself: nothing
    T(39, "", "", R), T(40, "P1", "#39, #777"),                                              # no P label = P2 -> P1; a closed blocker is ignored
]
WANT = {1: 1, 3: 1, 4: 1, 6: 2, 10: 1, 14: 1, 35: 1, 36: 1, 39: 1}
got = {n: r["to"] for n, r in UP.raises(BACKLOG, cards={29}).items()}
wrong = [f"#{n}: expected {WANT.get(n, 'no raise')}, got {got.get(n, 'no raise')}" for n in sorted(set(WANT) | set(got)) if WANT.get(n) != got.get(n)]
assert not wrong, "\n".join(wrong)
r = UP.raises(BACKLOG, cards={29})
assert r[1] == {"from": 3, "to": 1, "blocks": [2], "why": "blocks #2 (P1)"}, r[1]
assert r[10]["why"] == "blocks #11 (P2), 3 tasks wait on it" and r[6]["why"] == "3 tasks wait on it", (r[10], r[6])

# the pick order: the raised task goes before an older P2; nothing else moves; the labels are not changed
q = [T(1, "P3", "", R), T(2, "P1", "#1"), T(50, "P2", "", R)]; before = json.dumps(q)
order = lambda issues, pool: [i["number"] for i in sorted(pool, key=RR.order_key(issues))]
pool = [q[2], q[0]]
assert order(q, pool) == [1, 50] and [i["number"] for i in sorted(pool, key=RR.queue_key)] == [50, 1], "raised in the order only"
assert order(pool, pool) == [50, 1], "the order must come from the FULL list: with the blocked task filtered out there is nothing to inherit"
assert json.dumps(q) == before
os.environ["HYGIENE_UNBLOCK_PRIORITY"] = "off"; assert order(q, pool) == [50, 1] and UP.effective(q) == {}, "undo: the flag restores the old order"
del os.environ["HYGIENE_UNBLOCK_PRIORITY"]
src = (Path(__file__).resolve().parent / "runner_gov_pass.py").read_text(encoding="utf-8")
assert "pick_order, nice = order_key(full), nice_only(full)" in src and "order=pick_order, nice=nice)" in src and "key=queue_key)" not in src, "the runner orders every queue by the effective priority, from the full list"

# the log: one line per change, none while nothing changes, one when the blocked task is gone
runs = Path(tempfile.mkdtemp()); logs = []
UP.tick(100, runs, q, logs.append); UP.tick(160, runs, q, logs.append)
assert logs == ["priority: #1 P3 -> P1 in the queue (blocks #2 (P1))"], logs
UP.tick(220, runs, [q[0], q[2]], logs.append); UP.tick(280, runs, [q[0], q[2]], logs.append)
assert len(logs) == 2 and logs[1].startswith("priority: #1 raise removed"), logs
assert [json.loads(l)["to"] for l in (runs / UP.LOG).read_text(encoding="utf-8").splitlines()] == [1, None]
# review of 5086: outside authors never lift a task (public repo); an issue with no author in the data still counts; the watchdog passes the open owner questions; a failed raise is logged
import trust
OUT = lambda n, body: {**T(n, "P1", body), "author": {"login": "someone-else"}}
base = [T(60, "P3", "", R)]
assert UP.raises(base + [OUT(61, "#60"), OUT(62, "#60"), OUT(63, "#60")]) == {}, "three outside issues lift nothing"
assert UP.raises(base + [{**T(64, "P1", "#60"), "author": {"login": trust.OWNER}}])[60]["to"] == 1, "the owner's issue lifts it"
assert UP.raises(base + [T(65, "P1", "#60")])[60]["to"] == 1, "no author in the data: counts as before"
wsrc = (Path(__file__).resolve().parent / "watchdog.py").read_text(encoding="utf-8")
assert 'UP.tick(time.time(), R.RUNS, c["open"], log, cards=asked_issues(OQ.open_list()))' in wsrc, "the watchdog passes the open owner questions"
assert "log_line(msg)" in (Path(__file__).resolve().parent / "runner_rungs.py").read_text(encoding="utf-8"), "a failed raise is one line in runner.log"
# review of 5093: the pick order skips the same carded tasks as the watchdog's log: the cards of the last pass are kept in the state file and read back
runs2 = Path(os.environ["RUNNER_RUNS"]); UP.tick(300, runs2, q, cards={1})
assert UP.cards_seen(runs2) == {1} and order(q, pool) == [50, 1], "a task with an open owner card is not raised in the pick order either"
UP.tick(360, runs2, q); assert UP.cards_seen(runs2) == set() and order(q, pool) == [1, 50], "card answered: raised again"
(runs2 / UP.STATE).write_text("not json", encoding="utf-8"); assert UP.cards_seen(runs2) == set() and order(q, pool) == [1, 50], "a bad file = no cards"
print("ok: test_5068_unblock_priority")
