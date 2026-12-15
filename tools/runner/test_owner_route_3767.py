"""#3767 (owner order 12 Dec: the owner is not on Slack): NO owner-meant message goes out as a direct message to the owner, to the private owner channel or with an owner mention;
every sender uses the Dot route (a top-level `FACTORY INFO ...` line in the private dot channel). A failed send is never silent.
Part 1 walks EVERY sender of an owner-meant message through a real Bridge and fails with the list of those that still use a forbidden route.
Part 2 is a static scan of the runner sources for a send to the owner id / owner channel or an owner mention.
Fakes only (fake ids, no token). Run: python3 tools/runner/test_owner_route_3767.py"""
import os, re, sys, tempfile, json, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-route3767-"); os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-route3767-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, tiers as TI, dot_approve as DA, slack_private_notice as PN, roy_push as RP

OWNER, DOT, DCH, OCH, ICH = "U0OWNER01", "U0DOT0001", "C0DOTCHAN1", "C0OWNERCH1", "C0INSPECT1"
now = [5000.0]

class Out:
    def __init__(s): s.sent, s.posted, s.flags, s.boom = [], [], [], False
    def send(s, role, text): s.sent.append((role, text)); return 0
    def post(s, ch, text):
        if s.boom: raise RuntimeError("slack 500")
        s.posted.append((ch, text)); return f"ts{len(s.posted)}"
    def flag(s, w): s.flags.append(w)

class Topics:
    allowed = ("news",)
    def _check(s, t): pass
    def ensure(s, t): return "C" + t
def mk():
    out = Out(); H = tempfile.mkdtemp(prefix="tiers-route-")
    br = B.Bridge(OWNER, send=out.send, flag=out.flag, names=[], clock=lambda: now[0], api_topics=Topics(), post=out.post)
    br.dot_channel = DCH; br.owner_channel = OCH; br.dot_from_channel = "C0FROMDOT1"; br.home = tempfile.mkdtemp(prefix="asks-route-")
    br.tiers = TI.Tiers(H, {"owner": OWNER, "dot": DOT}, alarm=lambda m: None, clock=lambda: now[0])
    br.approvals = DA.Approvals(br.state.setdefault("approvals", {}), br, card_channel=ICH, clock=lambda: now[0], names=[])
    return br, out

def forbidden(p):
    """-> why a post is a forbidden owner route, or ''."""
    ch, text = p
    if ch == OWNER or str(ch).startswith("D"): return "direct message to the owner"
    if ch == OCH: return "private owner channel"
    if f"<@{OWNER}>" in text or "<!channel>" in text or "<!here>" in text: return "owner mention"
    return ""

def inst(text): return {"op": "instant", "topic": "dot", "text": text, "by": "inspector"}
def op(o, **kw): return {"by": "inspector", "op": o, **kw}
ACT = "merge PR 2197 head abc1234def56"

def s_dm(br): return br.outbox(op("dm", text="build is red"))
def s_ask(br): return br.outbox(op("post", topic="owner-ask", text="Is the test ok?"))
def s_news(br): return br.outbox(op("post", topic="news", text="A merge landed"))
def s_status(br): return br.outbox(op("status", topic="news", text="SOS lane stuck", urgent=True))
def s_question_dot(br): return br.outbox(inst("QUESTION FOR OWNER: pay the invoice?"))
def s_ledger(br):
    br.handle({"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "message", "user": OWNER, "channel": "CMAIN", "text": "what is open?", "ts": "9.9"}}})
def s_news_batch(br):
    br.noise.news("PR 14 merged"); now[0] += 4 * 3600; br.noise.st["last_out"] = 0; br.flush()
def s_private_notice(br):
    class Api:
        def list(s): return [{"id": DCH, "name": "factory-to-dot"}]
    marker = Path(tempfile.mkdtemp(prefix="pn-")) / "m"; PN._last[0] = 0.0
    PN.run(Api(), lambda ch, t: br.owner_route(t), br.dot_channel, lambda m: None, clock=lambda: now[0], marker=marker)
def s_approval_counted(br):
    br.approvals.expect("oq-a1b2c3d4e5f6-111111", "A", ref="abc1234def56", action=ACT, kind="merge_ok")
    br.handle({"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "message", "user": DOT, "channel": DCH, "text": 'ROY APPROVE oq-a1b2c3d4e5f6-111111 "yes"', "ts": "9.1"}}})
def s_approval_expired(br):
    br.approvals.expect("oq-a1b2c3d4e5f6-222222", "A", ref="abc1234def56", action=ACT, kind="merge_ok"); now[0] += 3 * 3600
    br.handle({"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "message", "user": DOT, "channel": DCH, "text": 'ROY APPROVE oq-a1b2c3d4e5f6-222222 "yes"', "ts": "9.2"}}})
def s_approval_code(br):      # the one-time code: it has NO private route any more (the Dot must never see it); nothing may be posted anywhere
    br.approvals.expect("oq-k-3", "A", action=ACT)

# (name, runner, must_reach_the_dot_channel)
SENDERS = [("dm op (slack_io.py dm, slack_accept.deliver)", s_dm, True), ("owner-ask (slack_io.py post --topic owner-ask)", s_ask, True), ("news post", s_news, True),
           ("status op, urgent news", s_status, True), ("QUESTION FOR OWNER in the dot channel", s_question_dot, True), ("ledger 'what is open' list", s_ledger, True),
           ("news summary (flush)", s_news_batch, True), ("private-channels notice (#2445)", s_private_notice, True), ("approval counted read-back", s_approval_counted, True),
           ("approval expired notice", s_approval_expired, True), ("approval code (no route)", s_approval_code, False)]

# ---------- part 1: every sender, one fresh bridge each ----------
bad, silent = [], []
for name, run, must_reach in SENDERS:
    br, out = mk(); now[0] = 5000.0
    try: run(br)
    except Exception as e: bad.append(f"{name}: raised {type(e).__name__}: {e}"); continue
    why = [forbidden(p) for p in out.posted if forbidden(p)]
    if why: bad.append(f"{name}: {why[0]}")
    if must_reach and not [p for p in out.posted if p[0] == DCH]: silent.append(f"{name}: nothing reached the dot channel")
    if not must_reach and out.posted: bad.append(f"{name}: posted {[p[0] for p in out.posted]} but a code has no route")
assert not bad, "owner-meant senders still using a forbidden route (DM, private owner channel or owner mention):\n  " + "\n  ".join(bad)
assert not silent, "owner-meant senders that did not use the Dot route:\n  " + "\n  ".join(silent)
print("ok every sender uses the Dot route:", len(SENDERS))

# every Dot-route line is a FACTORY INFO line (or the dot channel's own protocol text), top-level
br, out = mk(); s_dm(br); s_ask(br); s_news(br)
assert all(t.startswith("FACTORY INFO ") for ch, t in out.posted if ch == DCH), out.posted
assert out.posted[1][1] == "FACTORY INFO QUESTION FOR OWNER: Is the test ok?", out.posted

# the approval code: audited refusal, flagged, nothing posted
br, out = mk(); s_approval_code(br)
assert "out:owner-code-no-route" in out.flags and not out.posted, "no code route: flagged, nothing posted"
assert br.approvals.s["oq-k-3"]["state"] == "waiting" and not br.approvals.s["oq-k-3"].get("codes"), "the question stays open; the plain yes route still works"

# ---------- a failed send is not dropped silently ----------
br, out = mk(); out.boom = True
r = s_dm(br)
assert r == "failed", f"a post that raises is reported as failed, not posted: {r}"
assert "out:post-failed" in out.flags and any("SLACK SEND FAILED" in t for who, t in out.sent if who == "inspector"), "flagged and the inspector is told"
br, out = mk(); br.dot_channel = ""
assert s_ask(br) == "refused" and not out.posted and "out:owner-route-missing" in out.flags and any("OWNER ROUTE" in t for who, t in out.sent if who == "inspector"), "no dot channel: nothing goes to another route; flagged, the inspector is told"
n = len(out.sent); s_ask(br); assert len(out.sent) == n, "the inspector line is once an hour, not one per message"
# a queued item an OLDER bridge left for the owner channel / with a mention is re-routed, not sent there
br, out = mk(); br.state["rt"] = {"tokens": 5.0, "t": now[0], "queue": [["news", f"<@{OWNER}> old news", "h1", "", now[0]], ["owner-ask", "old question", "h2", "", now[0]]], "last": {}}
br._drain(); assert [p for p in out.posted if forbidden(p)] == [] and [p[0] for p in out.posted] == [DCH, DCH], out.posted
print("ok failed sends are not silent")

# ---------- the Roy push: the card goes to the dot channel and registers for the Dot yes whenever a dot channel exists ----------
class Conf: dot_channel, owner_channel = DCH, OCH
real = B.load_conf; B.load_conf = lambda *a, **k: Conf
try: assert RP._private() is True, "private = a dot channel exists"
finally: B.load_conf = real
class ConfNoDot: dot_channel, owner_channel = "", OCH
B.load_conf = lambda *a, **k: ConfNoDot
try: assert RP._private() is False, "an owner channel alone is not a route any more"
finally: B.load_conf = real
print("ok roy_push route")

# ---------- part 2: static scan of the runner sources (no test files) ----------
SRC = [p for p in HERE.glob("*.py") if not p.name.startswith("test_") and p.name not in ("slack_e2e.py", "slack_accept.py")]
PATTERNS = [(re.compile(r"<@\{[^}]*owner_id[^}]*\}"), "an owner mention"), (re.compile(r"\b(?:post|_realtime|reply)\([^)#]*\bowner_(?:id|channel)\b"), "a send to the owner id / owner channel"),
            (re.compile(r"\bowner_channel\b[^#\n]*\bpost\(|\bpost\([^#\n]*\bowner_channel\b"), "a post to the owner channel")]
hits = []
for f in SRC:
    for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        code = line.split("  # ")[0] if "  # " in line else line
        if code.lstrip().startswith("#") or code.lstrip().startswith('"""'): continue
        for rx, why in PATTERNS:
            if rx.search(code): hits.append(f"{f.name}:{i}: {why}: {code.strip()[:110]}")
assert not hits, "runner code that still sends to the owner id, the owner channel or with an owner mention:\n  " + "\n  ".join(hits)
print("ok static scan:", len(SRC), "files")
print("ok test_owner_route_3767")
