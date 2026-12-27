"""An owner card is posted at once at any hour (#6312, owner order 27 Dec, replaces the 09:00 hold of #4597), and a full queue never loses one. Run: python3 tools/runner/test_owner_round_hold.py"""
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
T7 = calendar.timegm((2026, 12, 17, 5, 0, 0)); T14 = T7 + 7 * 3600   # 07:00 / 14:00 Israel
def posted(): return [c for i in g.issues.values() for c in i["comments"] if OQ.KEY_RE.search(c["body"])]
def queued(): return OQ._state().get("pending", [])

# with the class list approved a card leaves at once, before and after 09:00, and is marked forwarded
OA.approve(home=HOME, gate_open=True)
for n, at in ((77, T7), (78, T14)):
    before = len(posted()); r = OQ.post(f"intake-{n}", f"QUESTION: Design {n}: blue? Recommend: yes", now=at)
    assert r and len(posted()) == before + 1 and not queued(), (n, r)
    assert OA.already_forwarded(HOME, OQ.key_of(f"intake-{n}", f"QUESTION: Design {n}: blue? Recommend: yes"))
# a failed post is queued and leaves in a later pass
g.fail = True; W, Q = "intake-79", "QUESTION: Design 79: round corners? Recommend: no"
assert OQ.post(W, Q, now=T7) is None and queued()[0]["tries"] == 1 and not OA.already_forwarded(HOME, OQ.key_of(W, Q))
g.fail = False; OQ.flush_pending(now=T7 + 600); assert len(posted()) == 3 and not queued() and OA.already_forwarded(HOME, OQ.key_of(W, Q))
# cards the older code still holds: more than 50, and every pass is cut short by the GitHub budget: each is posted once, none is lost
OQ._save({**OQ._state(), "pending": [{"window": f"intake-{n}", "question": f"QUESTION: Old {n}: x? Recommend: yes", "tail": "", "gates": [], "tries": 0, "alarmed": False,
                                      "held_until_round": True, "held_at": T14} for n in range(100, 165)]})
left, calls = OQ.ghcache.quick_left, [0]
def short(): calls[0] += 1; return calls[0] % 21 != 0
OQ.ghcache.quick_left = short
for k in range(20): OQ.flush_pending(now=T14 + k * 60)
OQ.ghcache.quick_left = left
assert len(posted()) == 3 + 65 and not queued(), (len(posted()), len(queued()))
# the CLI prints the link of the card, not a promise for later
import io, contextlib
b = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
with contextlib.redirect_stdout(b): OQ.main(["ask", "intake-80", "Design 80: x? Recommend: yes", "--why", "w", "--keep", "money"])
b.flush(); out = b.buffer.getvalue().decode(); assert "held" not in out and len(posted()) == 69, out
print("test_owner_round_hold: ok")
