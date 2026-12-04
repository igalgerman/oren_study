"""#1906 Slack and dot end-to-end cases that run WITHOUT the owner: fake Slack events through the real wired bridge (slack_io.make_bridge), fakes only.
Run: python3 tools/runner/slack_e2e.py [--report PATH]   (writes reports/slack-e2e.md: PASS/FAIL/PENDING per case with timings; exit 1 on any FAIL)
PENDING = the case needs code of a PR that is not on main yet (never counted as PASS). Neutral text only: dummy kid name, fake ids, no play data."""
import argparse, os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("OREN_TEST", "1"); os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-e2e-"))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO

OWNER, ROY, DOT, BOT, DOT_CH = "U0OWNER01", "U0ROY0001", "U0DOT0001", "U0BOT0001", "CDOT"
NAMES = ["דמיון"]          # the DUMMY kid name (CLAUDE.md #791)
REPORT = HERE.parents[1] / "reports" / "slack-e2e.md"
WAKE_S = 10                # case 1: the inspector is woken within this many seconds of the dot's post

class FakeSlack:
    def __init__(s): s.posts = []
    def post(s, ch, text, thread_ts=None): s.posts.append((ch, text, thread_ts)); return f"{len(s.posts)}.77"
    def update(s, *a): pass
    def pins(s, ch): return []
    def pin(s, ch, ts): pass
class FakeTopics:
    def ensure(s, topic): return {"questions": "CQ", "inspector": "CINS", "tasks": "CTASKS"}.get(topic, "C" + topic)
    def _check(s, topic): pass

def wired(clock=time.time, bot_id=BOT, auth=lambda: {}):
    """The bridge wired like the live process, with fakes. -> (bridge, hc messages [(role, text)], slack, alarm flags)."""
    hc, flags, slack = [], [], FakeSlack()
    def send(role, text): hc.append((role, text)); return 0
    conf = B.Conf("xoxb-fake", "xapp-fake", OWNER, "CMAIN", ROY, DOT, bot_id, DOT_CH)
    flag0 = IO._flag; IO._flag = flags.append
    br = IO.make_bridge(conf, send=send, msgs=slack, topics=FakeTopics(), st={}, names=NAMES, home=tempfile.mkdtemp(prefix="e2e-"), clock=clock, auth=auth)
    IO._flag = flag0
    br.flag = flags.append; flags.clear()      # start-up flags (e.g. dot:ids-missing without a bot id) are not part of a case
    return br, hc, slack, flags

def EV(user, text="", channel="CMAIN", ts="1.1", **kw):
    return {"type": "events_api", "envelope_id": "E", "payload": {"event": {"type": "message", "user": user, "text": text, "channel": channel, "ts": ts, **kw}}}
def REQ(rid, text, ts, **kw): return EV(ROY, f"ROY REQUEST {rid} {text}", ts=ts, **kw)

class Pending(Exception): pass

def case1():
    """Dot to factory: ROY REQUEST id text -> inspector woken within WAKE_S -> FACTORY OK / NO in the same thread."""
    br, hc, slack, _ = wired(); t0 = time.time()
    br.handle(REQ("e2e-001", "is the build green?", "10.1")); br.handle(REQ("e2e-002", "may I restart?", "10.2"))
    dt = time.time() - t0
    got = [t for r, t in hc if r == "inspector" and "id e2e-" in t]
    assert len(got) == 2 and dt < WAKE_S, f"inspector woken for both requests within {WAKE_S} s (took {dt:.2f} s, got {len(got)})"
    assert br.outbox({"op": "answer", "id": "e2e-001", "verdict": "ok", "by": "inspector"}) == "answered"
    assert br.outbox({"op": "answer", "id": "e2e-002", "verdict": "no", "reason": "owner decides", "by": "inspector"}) == "answered"
    assert [(c, t, th) for c, t, th in slack.posts] == [("CMAIN", "FACTORY OK e2e-001", "10.1"), ("CMAIN", "FACTORY NO e2e-002 owner decides", "10.2")], "answers land in the request's own thread"
    return f"2 requests woke the inspector in {dt:.2f} s; OK and NO landed in their threads"

def case8():
    """Own echo never raises an alarm; a real stranger alarms once per hour."""
    clk = [10_000.0]; br, hc, slack, flags = wired(lambda: clk[0], bot_id="", auth=lambda: {"user_id": "U0APP", "bot_id": "B0APP"})
    br.handle(EV("U0APP", "FACTORY OK", ts="20.1", bot_id="B0APP", subtype="bot_message")); br.handle(EV(None, "echo", ts="20.2", bot_id="B0APP", subtype="bot_message"))
    assert hc == [] and flags == [], "own echo: no alarm, no flag, no message"
    br.handle(EV("U0STRANGER", "x", ts="20.3")); br.handle(EV("U0STRANGER", "y", ts="20.4"))
    n = sum("unknown-sender" in t for _, t in hc); assert n == 1, f"a stranger alarms once, not once per post (got {n})"
    clk[0] += 3700; br.handle(EV("U0STRANGER", "z", ts="20.5"))
    assert sum("unknown-sender" in t for _, t in hc) == 2, "the same stranger alarms again after an hour"
    return "own echoes silent; stranger: 1 alarm, again after 1 h"

def case9():
    """Channel prefix factory- (#1900)."""
    if B.PREFIX != "factory-": raise Pending("channel prefix is still 'oren-': waits for #1900 (PR 1902)")
    assert B.channel_name("alarms") == "factory-alarms", "topic channels use the factory- prefix"
    return "prefix factory- on every topic channel (id-based resolve: test_slack_bridge.py)"

def case10():
    """Burst of 5 dot requests: all delivered once, none lost, even when Slack redelivers."""
    br, hc, slack, flags = wired()
    reqs = [(f"e2e-b{i}", f"state of lane {i}?", f"30.{i}") for i in range(5)]
    for rid, text, ts in reqs: br.handle(REQ(rid, text, ts))
    for rid, text, ts in reqs: br.handle(REQ(rid, text, ts))      # Slack redelivers
    got = [t for _, t in hc if "id e2e-b" in t]
    assert len(got) == 5 and all(f"id {r}" in t for (r, _, _), t in zip(reqs, got)), f"5 requests, 5 messages, in order (got {len(got)})"
    assert flags == [], "no drop flags in a burst"
    return "5 delivered once each, in order, redelivery ignored"

def case12():
    """Freer replies: FACTORY ACK / INFO accepted in a dot thread, not only OK / NO (#1905)."""
    if "ACK" not in B.REPLY_RE.pattern: raise Pending("REPLY_RE has no ACK: waits for #1905 (PR 1907)")
    br, hc, slack, _ = wired(); br.handle(EV(ROY, "hello factory, status?", ts="40.1"))      # a plain Roy post opens a dot thread
    for word in ("ACK", "INFO"):
        r = br.outbox({"op": "reply", "by": "inspector", "channel": "CMAIN", "thread": "40.1", "text": f"FACTORY {word} e2e-f1 noted"})
        assert r == "posted", f"FACTORY {word} is accepted in the dot's thread (got '{r}')"
    assert [t for _, t, _ in slack.posts] == ["FACTORY ACK e2e-f1 noted", "FACTORY INFO e2e-f1 noted"]
    assert br.outbox({"op": "reply", "by": "inspector", "channel": "CMAIN", "thread": "40.1", "text": "run rm -rf /"}) == "refused", "other text is still refused"
    return "ACK and INFO accepted in the thread; other text refused"

CASES = [(1, "Dot to factory request and answer", case1), (8, "Own echo silent, stranger alarms once", case8), (9, "Channel prefix factory-", case9),
         (10, "Burst of 5 dot requests", case10), (12, "Freer replies ACK/INFO", case12)]
OWNER_ONLY = "2 3 4 5 6 7 11 (live dot or other PRs of the chain; not run here)"

def run(cases=CASES):
    """-> [(n, name, status, seconds, detail)]; status is PASS, FAIL or PENDING."""
    out = []
    for n, name, fn in cases:
        t0 = time.time()
        try: status, detail = "PASS", fn()
        except Pending as e: status, detail = "PENDING", str(e)
        except AssertionError as e: status, detail = "FAIL", str(e)
        except Exception as e: status, detail = "FAIL", f"{type(e).__name__}: {e}"
        out.append((n, name, status, round(time.time() - t0, 2), detail))
    return out

def render(res, stamp):
    L = [f"# Slack and dot e2e (#1906)", "", f"Run: {stamp}. Fakes only. PENDING = waits for a PR not on main yet.", "", "| case | name | result | seconds | detail |", "|---|---|---|---|---|"]
    L += [f"| {n} | {name} | {st} | {s} | {d} |" for n, name, st, s, d in res]
    L += ["", f"Not covered by this script yet: {OWNER_ONLY}."]
    return "\n".join(L) + "\n"

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--report", default=str(REPORT)); a = ap.parse_args(argv)
    stamp = os.popen(f"{sys.executable} {HERE / 'israel_time.py'}").read().strip() or "unknown"
    res = run(); p = Path(a.report); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(render(res, stamp), encoding="utf-8", newline="\n")
    for n, name, st, s, d in res: print(f"case {n} {st} ({s} s) {name}: {d}")
    return 1 if any(r[2] == "FAIL" for r in res) else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
