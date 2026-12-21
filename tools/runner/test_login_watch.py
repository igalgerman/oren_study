"""#2749: a revoked cloud login: ONE owner card + ONE push (no repeat within 3 h), a 5 min probe ends the pause at the first success,
the stall alarm names the cause. Run: python3 tools/runner/test_login_watch.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import login_watch as L

T0 = 1_800_000_000
sf = lambda: Path(tempfile.mkdtemp()) / "login_revoked.json"
assert L.is_login_error("Error: login revoked, run claude login")
assert L.is_login_error("Your session has expired. Please run /login")
assert L.is_login_error("OAuth access token has been revoked")  # #3804
assert not L.is_login_error("revoked the old branch protection rule") and not L.is_login_error("token count 12 for this run")
assert not L.is_login_error("LIMIT: start limit") and not L.is_login_error("")

class W:
    def __init__(self): self.cards, self.pushes, self.cleared = [], [], 0
    def card(self, it): self.cards.append(it); return True
    def push(self, t): self.pushes.append(t); return 1
    def clear(self): self.cleared += 1
w, f = W(), sf()
# 1. not a login error: nothing
assert L.on_refusal("no checkout", T0, w.card, w.push, f) is False and not w.cards
# 2. login error: one card (<=3 Hebrew steps + a done check) and one push
assert L.on_refusal("Error: login revoked", T0, w.card, w.push, f) is True
assert len(w.cards) == 1 and len(w.pushes) == 1
c = w.cards[0]; assert len(c["steps_he"]) <= 3 and c["check"] and any("א" <= ch <= "ת" for ch in c["title_he"]), c
# 3. no repeat within 3 h, again after 3 h
assert L.on_refusal("Error: login revoked", T0 + 2 * 3600, w.card, w.push, f) is False and len(w.cards) == 1 and len(w.pushes) == 1
assert L.on_refusal("Error: login revoked", T0 + 3 * 3600 + 1, w.card, w.push, f) is True and len(w.pushes) == 2
assert L.active(f) and "login" in L.why(f)
# 4. probe: every 5 min; a failure keeps the pause, the first success ends it
calls = []
def bad(): calls.append(1); return False
def good(): calls.append(1); return True
t = T0 + 4 * 3600
assert L.probe(t, bad, w.clear, f) == "failed" and len(calls) == 1
assert L.probe(t + 120, good, w.clear, f) == "wait" and len(calls) == 1          # not yet 5 min
assert L.probe(t + 301, bad, w.clear, f) == "failed" and w.cleared == 0
assert L.probe(t + 602, good, w.clear, f) == "resumed" and w.cleared == 1 and not L.active(f)
assert L.probe(t + 1000, good, w.clear, f) == "idle" and len(calls) == 3          # nothing to probe when no revoke
# 4b. refusal -> probe success -> refusal again within 3 h: no second card/push (the 3 h mark survives the resume)
f3 = sf(); w3 = W(); L.on_refusal("login revoked", T0, w3.card, w3.push, f3)
assert L.probe(T0 + 400, good, w3.clear, f3) == "resumed" and not L.active(f3)
assert L.on_refusal("login revoked", T0 + 900, w3.card, w3.push, f3) is False and len(w3.cards) == 1 and len(w3.pushes) == 1 and L.active(f3)
assert L.on_refusal("login revoked", T0 + 3 * 3600 + 1, w3.card, w3.push, f3) is True and len(w3.pushes) == 2
# 4c. default_check reads loggedIn from the JSON
import remote
def _chk(rc, out):
    remote.sh = lambda cmd, env=None: (rc, out); return L.default_check()
_sh = remote.sh
assert _chk(0, '{"loggedIn": true}') is True and _chk(0, '{"loggedIn": false}') is False and _chk(1, '{"loggedIn": true}') is False
assert _chk(0, "Logged in as x") is True and _chk(0, "Not logged in") is False
remote.sh = _sh
assert not L.is_login_error("gh: HTTP 401 Bad credentials")
# 5. a probe that raises is a failure, never a crash
f2 = sf(); L.on_refusal("login revoked", T0, w.card, w.push, f2)
def boom(): raise OSError("x")
assert L.probe(T0 + 400, boom, w.clear, f2) == "failed"

# 6. the runner: a revoked-login refusal is named by the stall refusal code; the pause ends when the probe clears it
import runner as R
R.RUNS = Path(tempfile.mkdtemp()); L.STATE = R.RUNS / "login_revoked.json"; L.RUNS = R.RUNS
R.record_refusal(5, "Error: login revoked, run claude login", T0)
(R.RUNS / "login_revoked.json").write_text(json.dumps({"at": T0, "noted": T0, "probe": T0}))
assert "login-revoked" in R.refusal_code(T0 + 60), R.refusal_code(T0 + 60)
L.resume(R.RUNS)
assert not R.remote_paused(R.refusal_state(), T0 + 60) and "login" not in R.refusal_code(T0 + 60)
print("ok login_watch")
