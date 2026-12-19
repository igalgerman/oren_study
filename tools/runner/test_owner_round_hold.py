"""#4597 hold owner cards for ONE daily round (09:00 Israel) without losing any. Run: python3 tools/runner/test_owner_round_hold.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, sys, calendar
from pathlib import Path
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import owner_q as OQ, owner_auto as OA
import alerts; alerts.state_of = lambda n: "live"
from fake_gh import FakeGH   # shared fake gh

tmp = Path(tempfile.mkdtemp()); OQ.CARD_CHECK = False; OQ.STATE = tmp / "owner_q.json"; OQ.READ_SLEEP = lambda s: None
OQ.CACHE = tmp / "c.json"; OQ.CACHE_TTL = 0; OQ.hebrew_of = lambda q: "HEB:" + q[:12]
HOME = Path(tempfile.mkdtemp()); OQ.AUTO_HOME = HOME
g = FakeGH(); OQ.GH = g
T7 = calendar.timegm((2026, 12, 17, 5, 0, 0)); T905 = calendar.timegm((2026, 12, 17, 7, 5, 0))   # 07:00 / 09:05 Israel
W, Q = "intake-77", "QUESTION: Design 77: should the star be blue? Recommend: yes"
def posted(): return [c for i in g.issues.values() for c in i["comments"] if OQ.KEY_RE.search(c["body"])]
KEY = OQ.key_of(W, Q)

# class list NOT approved: the old behaviour, posted at once
r = OQ.post("intake-1", "QUESTION: Design 1: other thing? Recommend: no"); assert r and len(posted()) == 1, r
# approved: held
OA.approve(home=HOME, gate_open=True)
r = OQ.post(W, Q, now=T7); assert isinstance(r, OQ.Held) and not r and r != "", repr(r)
assert len(posted()) == 1, "(a) a card at 07:00 is not posted"
p = [x for x in OQ._state()["pending"] if x["window"] == W]; assert p and p[0].get("held_until_round"), "kept in pending with the mark"
assert isinstance(OQ.post(W, Q, now=T7 + 60), OQ.Held) and len([x for x in OQ._state()["pending"] if x["window"] == W]) == 1, "no duplicate"
OQ.flush_pending(now=T7 + 120); assert len(posted()) == 1, "before the round hour nothing leaves"
OQ.flush_pending(now=T905); assert len(posted()) == 2, "(a) posted at 09:05"
assert "HEB:" in OQ._state()["texts"][KEY]["text"], "released held card carries the Hebrew (private text store)"
assert OA.already_forwarded(HOME, KEY), "forwarded only after the post worked"
assert not any(x["window"] == W for x in OQ._state()["pending"])
OQ.flush_pending(now=T905 + 900); assert len(posted()) == 2, "(c) not forwarded twice in one round"
# a card after the round waits for the next day
W2, Q2 = "intake-78", "QUESTION: Design 78: bigger button? Recommend: yes"
assert isinstance(OQ.post(W2, Q2, now=T905 + 3600), OQ.Held)
OQ.flush_pending(now=T905 + 7200); assert len(posted()) == 2, "late card waits for the next round"
OQ.flush_pending(now=T905 + 86400); assert len(posted()) == 3, "next day's round posts it"
# (b) a failed post after 09:00 is retried and tries grow
W3, Q3 = "intake-79", "QUESTION: Design 79: round corners? Recommend: no"
nd = T905 + 2 * 86400
assert isinstance(OQ.post(W3, Q3, now=nd - 7200), OQ.Held)
g.fail = True; OQ.flush_pending(now=nd)
p = next(x for x in OQ._state()["pending"] if x["window"] == W3); assert p["tries"] == 1 and not p.get("held_until_round"), p
assert not OA.already_forwarded(HOME, OQ.key_of(W3, Q3)), "not marked forwarded after a failed post"
OQ.flush_pending(now=nd + 600); assert next(x for x in OQ._state()["pending"] if x["window"] == W3)["tries"] == 2, "tries grow"
g.fail = False; OQ.flush_pending(now=nd + 1200); assert len(posted()) == 4 and OA.already_forwarded(HOME, OQ.key_of(W3, Q3)), "(b) posted on the next retry"
# the CLI line
import io, contextlib
b = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
with contextlib.redirect_stdout(b): OQ.main(["ask", "intake-80", "Design 80: x? Recommend: yes", "--why", "w", "--keep", "money"])
b.flush(); out = b.buffer.getvalue().decode(); assert "held for the 09:00 round" in out, out
print("test_owner_round_hold: ok")
