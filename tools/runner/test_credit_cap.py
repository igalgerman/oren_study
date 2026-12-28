"""#2478 credit cap: daily spend cap (1.5x linear pace), plan first while under pace, skip nothing-to-read, stop on repeated errors, 80 percent alarm.
Run: python3 tools/runner/test_credit_cap.py"""
import os, tempfile, json; os.environ["OREN_TEST"] = "1"
from pathlib import Path
from datetime import date, datetime, time as dtime
import credit_cap as C

CFG = {"credit_review": {"credit_monthly_usd": 200, "credit_day": 29, "max_budget_usd": 3.0}}
TODAY = date(2026, 12, 5)
NOON = datetime.combine(TODAY, dtime(12)).timestamp()
def runs(rows=()):
    r = tempfile.mkdtemp(prefix="cc-")
    with open(Path(r) / "credit_review_ledger.jsonl", "w", encoding="utf-8") as f:
        for ts, c, st in rows: f.write(json.dumps({"ts": ts, "status": st, "cost_usd": c}) + "\n")
    return r
BEHIND = {"level": "behind", "at": NOON}; AHEAD = {"level": "ahead", "at": NOON}

# cap = 1.5 x linear pace = 1.5 * 200 / 30 days of the cycle (30 Nov..29 Dec... cycle 30 Nov-29 Dec) -> about 5 percent
cap = C.daily_cap(CFG, TODAY); assert 9.5 <= cap <= 10.5, cap
# rollback by config
assert C.skip_reason({"credit_cap": {"enabled": False}, **CFG}, runs(), NOON, BEHIND, TODAY) == ""
# plan first: plan under pace -> skip; plan ahead / unknown / stale -> allowed
assert "plan" in C.skip_reason(CFG, runs(), NOON, BEHIND, TODAY)
assert C.skip_reason(CFG, runs(), NOON, AHEAD, TODAY) == ""
assert C.skip_reason(CFG, runs(), NOON, {}, TODAY) == "" and C.skip_reason(CFG, runs(), NOON, {"level": "behind", "at": NOON - 99999}, TODAY) == ""
# daily cap: spend today counts, yesterday does not
r = runs([(NOON - 3600, 9.0, "ok")]); assert "cap" in C.skip_reason(CFG, r, NOON, AHEAD, TODAY)
r = runs([(NOON - 86400 * 1.2, 50.0, "ok"), (NOON - 3600, 2.0, "ok")]); assert C.skip_reason(CFG, r, NOON, AHEAD, TODAY) == ""
# repeated errors: 3 failures in a row pause the lane, a good run resets, ONE alarm
r = runs(); sent = []
for i in range(2): C.note_run("error", r, NOON + i, CFG, sent.append)
assert C.skip_reason(CFG, r, NOON + 5, AHEAD, TODAY) == "" and not sent
C.note_run("unread", r, NOON + 3, CFG, sent.append)
assert "errors" in C.skip_reason(CFG, r, NOON + 60, AHEAD, TODAY) and len(sent) == 1
assert C.skip_reason(CFG, r, NOON + 3 * 3600, AHEAD, TODAY) == "", "pause ends"
C.note_run("ok", r, NOON + 3 * 3600, CFG, sent.append); assert json.loads((Path(r) / "credit_cap.json").read_text())["fails"] == 0
# 80 percent alarm: once a day, no dollars in the text
r = runs([(NOON - 100, 8.5, "ok")]); sent = []
C.check_alarm(CFG, r, NOON, sent.append, TODAY); C.check_alarm(CFG, r, NOON + 60, sent.append, TODAY)
assert len(sent) == 1 and "80" in sent[0], sent
r = runs([(NOON - 100, 3.0, "ok")]); sent = []; C.check_alarm(CFG, r, NOON, sent.append, TODAY); assert not sent
# nothing to read: empty diff or only built copies
assert C.nothing_to_read([]) and C.nothing_to_read(["oren2/index.html", "oren2/cf/public/index.html"])
assert not C.nothing_to_read(["oren2/index.html", "oren2/talents.js"]) and not C.nothing_to_read(None)
# replay: a lane trying every hour on a month with the cap: no day above 1.5x linear pace, credit lasts to the 29th
r = tempfile.mkdtemp(prefix="cc-"); start = datetime(2026, 11, 30, 0, 0).timestamp(); total = 0.0; worst = 0.0
for d in range(29):
    day = start + d * 86400; spent = 0.0
    for h in range(24):
        now = day + h * 3600 + 1
        if C.skip_reason(CFG, r, now, AHEAD, date.fromtimestamp(now)) == "":
            open(Path(r) / 'credit_review_ledger.jsonl', 'a').write(json.dumps({'ts': now, 'status': 'ok', 'cost_usd': 3.0}) + '\n'); spent += 3.0     # worst case: every run spends its full budget
    total += spent; worst = max(worst, spent)
assert worst <= 1.5 * 200 / 30 + 1e-6, worst
assert total <= 200, total
# #5699 the approved monthly amount is a hard stop: spend since the cycle start (+ reserved) + this run's budget never passes it, with the day cap off too
r = runs([(NOON - 86400 * 2, 197.5, "ok")])
assert "monthly" in C.skip_reason(CFG, r, NOON, AHEAD, TODAY)
assert "monthly" in C.skip_reason({"credit_cap": {"enabled": False}, **CFG}, r, NOON, AHEAD, TODAY)
assert C.reserve({"credit_cap": {"enabled": False}, **CFG}, r, NOON, AHEAD, TODAY)[1] is None
r = runs([(NOON - 86400 * 2, 197.0, "ok")]); assert "monthly" not in C.skip_reason(CFG, r, NOON, AHEAD, TODAY), "exactly the amount is allowed"
BIG = {"credit_cap": {"enabled": False}, **CFG}; assert C.reserve(BIG, r, NOON, AHEAD, TODAY)[0] == "" and "monthly" in C.reserve(BIG, r, NOON, AHEAD, TODAY)[0], "a reserved run counts"
r = runs([(datetime(2026, 11, 29, 12).timestamp(), 199.0, "ok")]); assert C.skip_reason(CFG, r, NOON, AHEAD, TODAY) == "", "the last cycle's spend does not count"
# HARD cap: varied run costs (a run may cost its whole budget) and runs that start together never pass 1.5x the pace
import random, threading; random.seed(7)
r = tempfile.mkdtemp(prefix="cc-"); toks = []; res = []
def start(): res.append(C.reserve(CFG, r, NOON, AHEAD, TODAY))
th = [threading.Thread(target=start) for _ in range(8)]; [t.start() for t in th]; [t.join() for t in th]
ok = [x for x in res if x[0] == ""]; assert len(ok) * 3.0 <= C.daily_cap(CFG, TODAY, r, NOON) and len(ok) == 3, res       # 8 at once: only 3 budgets of 3.0 fit the cap
for _, tok in ok: C.release(r, tok)
r = tempfile.mkdtemp(prefix="cc-"); worst = 0.0
for d in range(29):
    day = start0 = datetime(2026, 11, 30).timestamp() + d * 86400; spent = 0.0
    for h in range(24):
        now = day + h * 3600 + 1
        for _ in range(3):                                   # three runs try to start in the same hour
            why, tok = C.reserve(CFG, r, now, AHEAD, date.fromtimestamp(now))
            if why: continue
            cost = random.choice([0.2, 1.0, 3.0]); spent += cost                       # real cost anywhere from tiny to the full budget
            open(Path(r) / "credit_review_ledger.jsonl", "a").write(json.dumps({"ts": now, "status": "ok", "cost_usd": cost}) + "\n"); C.release(r, tok)
    worst = max(worst, spent)
assert worst <= 1.5 * 200 / 30 + 1e-6, worst
n, w, ok = C.replay(r, CFG); assert ok and w <= 150, (n, w)
r2 = runs([(NOON, 20.0, "ok")]); assert C.replay(r2, CFG)[2] is False
print("credit_cap ok")
# wiring: credit_review.review and credit_jobs.tick obey the gate (no SDK call when it says skip)
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="cc-run-")
import credit_review as A, credit_jobs as J, pace
kf = Path(tempfile.mkdtemp(prefix="cc-key-")) / "k"; kf.write_text("sk-test", encoding="utf-8"); ENV = {"OREN_API_KEY_FILE": str(kf)}
ON = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True, "credit_monthly_usd": 200, "max_budget_usd": 3.0}}
r = runs(); Path(r, "pace.json").write_text(json.dumps(BEHIND)); calls = []
async def q(prompt, options):
    calls.append(1); return
    yield
assert A.review(1, 2, "P", ".", "opus", "high", ON, env=ENV, now=NOON, runs=r, query_fn=q, today=TODAY) is None and not calls, "plan first: no call"
assert J.tick(ON, r, NOON, pace_status="behind", prs_waiting=0, lane_state="idle", env=ENV, start_fn=lambda j, t: calls.append(j) or True) is None and not calls
print("credit_cap wiring ok")

# jobs: 3 failed jobs in a row pause the lane (note_run from run_job)
import credit_jobs as J2
r = runs(); Path(r, "pace.json").write_text(json.dumps(AHEAD)); ON2 = {**ON, "credit_cap": {"pause_minutes": 120}}
async def boom(prompt, options):
    raise RuntimeError("boom")
    yield
for i in range(3): J2.run_job("test_gap", "x", ON2, runs=r, env=ENV, query_fn=boom, now=NOON + i)
assert "errors" in C.skip_reason(ON2, r, NOON + 60, AHEAD, TODAY), "3 failed jobs pause the lane"
assert not json.loads((Path(r) / "credit_cap.json").read_text()).get("reserved"), "reservations released"
print("credit_cap jobs ok")

# #2875: the 7 Dec case. Balance 66 with 22 days left: need 3 -> cap 4.5, and with a 3.0 run budget the lane stops once 1.5 is spent (4 runs of 0.41).
import credit_pace as P
D7 = date(2026, 12, 7); N7 = datetime.combine(D7, dtime(12)).timestamp()
OLD = {"credit_review": {"credit_monthly_usd": 200, "credit_day": 29, "max_budget_usd": 3.0, "console_balance_usd": 66.35 + 4 * 0.41, "console_note_date": "2026-12-07"}}
LIVE = __import__("tomllib").loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))   # the tracked values only (a test, not a settings read)
NEW = {"credit_review": {**OLD["credit_review"], "credit_lanes_max": 3, "credit_lanes_min": LIVE["credit_review"]["credit_lanes_min"]}, "credit_cap": LIVE["credit_cap"], "credit_cap_normal": LIVE["credit_cap_normal"]}
def day_runs(cfg, pace_state):
    r = runs(); n = 0
    while n < 200:
        why, tok = C.reserve(cfg, r, N7 + n, pace_state, D7)
        if why: return n, why
        open(Path(r) / "credit_review_ledger.jsonl", "a").write(json.dumps({"ts": N7 + n, "status": "ok", "cost_usd": 0.41}) + chr(10)); C.release(r, tok); n += 1
    return n, ""
n, why = day_runs(OLD, {}); assert n == 4 and "cap" in why, (n, why)                                # the old rules reproduce the bug
n, why = day_runs(NEW, {"level": "behind", "at": N7}); assert n >= 55 and "cap" in why, (n, why)   # the shipped config: bigger pace, still capped, no plan-first block
assert C.daily_cap(NEW, D7, runs(), N7) <= 4.0 * 200 / 30 + 1e-6
assert P.tick(NEW, runs([(N7 - 60, 50.0, "ok")]), N7, today=D7)["lanes"] == 3                      # ahead of the need: the 3 lanes stay open
print("credit_cap bigger pace ok")

# #2897: the raised lane floor (credit_lanes_min 3) ends with the current credit period; from the renewal day the normal floor (1) is back by itself.
D28 = date(2026, 12, 28); D29 = date(2026, 12, 29)
N28 = datetime.combine(D28, dtime(12)).timestamp(); N29 = datetime.combine(D29, dtime(12)).timestamp()
assert P.tick(NEW, runs([(N28 - 60, 50.0, "ok")]), N28, today=D28)["lanes"] == 3, "inside the period the raised floor holds"
assert P.tick(NEW, runs([(N29 - 60, 50.0, "ok")]), N29, today=D29)["lanes"] == 1, "next period: lanes follow the normal rule (floor 1) again"
assert P.settings(NEW, D28)["credit_lanes_min"] == 3 and P.settings(NEW, D29)["credit_lanes_min"] == 1
print("credit_pace floor period change ok")
