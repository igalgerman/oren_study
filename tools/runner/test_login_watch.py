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
L.IS_PC = True
w, f = W(), sf()
# 1. not a login error: nothing
assert L.on_refusal("no checkout", T0, w.card, w.push, f) is False and not w.cards
# 2. login error: one card (<=3 Hebrew steps + a done check) and one push
assert L.on_refusal("Error: login revoked", T0, w.card, w.push, f) is True
assert len(w.cards) == 1 and len(w.pushes) == 1
c = w.cards[0]; assert len(c["steps_he"]) <= 3 and c["check"] and any("א" <= ch <= "ת" for ch in c["title_he"]), c
assert c["steps_he"][0] == "לפתוח טרמינל במחשב"
assert "3 צעדים" in w.pushes[0]
L.IS_PC = False
server = W()
assert L.on_refusal("Error: login revoked", T0, server.card, server.push, sf())
command = "ssh -t factory .local/bin/claude auth login"
assert server.cards[0]["steps_he"] == [command]
assert command in server.pushes[0] and "לפתוח טרמינל" not in server.pushes[0]
L.IS_PC = True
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
from unittest.mock import patch
_refusal_file = R.RUNS / "remote_refused.json"
_unlink = Path.unlink
def _check_resume_unlink(path, *args, **kwargs):
    if path == _refusal_file:
        assert R.FileLock("remote_refused").info()[0] == os.getpid()
    return _unlink(path, *args, **kwargs)
with patch.object(Path, "unlink", _check_resume_unlink):
    L.resume(R.RUNS)
assert not _refusal_file.exists()
assert not R.remote_paused(R.refusal_state(), T0 + 60) and "login" not in R.refusal_code(T0 + 60)
# 7. #5722 days left per login: one line each, "cannot be read" when unknown, no token in any line or stored file. Fakes only.
NOW, DAY = 1_800_000_000, 86400
cred = Path(tempfile.mkdtemp()) / ".credentials.json"
cred.write_text(json.dumps({"claudeAiOauth": {"accessToken": "sk-SECRET-a", "refreshToken": "sk-SECRET-r", "expiresAt": (NOW + 3600) * 1000,
                                              "refreshTokenExpiresAt": (NOW + 20 * DAY) * 1000}}), encoding="utf-8")
assert L.expiry_claude(cred) == (True, NOW + 20 * DAY)
cred.write_text(json.dumps({"claudeAiOauth": {"accessToken": "sk-SECRET-a", "expiresAt": (NOW + 3600) * 1000}}), encoding="utf-8")
assert L.expiry_claude(cred) == (True, None)          # the short access token expiry is NOT the login expiry
assert L.expiry_claude(cred.with_name("no-such")) == (False, None)
HEAD = "HTTP/2.0 200 OK\nGithub-Authentication-Token-Expiration: 2027-01-20 08:00:00 UTC\n\n{\"token\": \"ghp_SECRET\"}"
asked = []
assert L.expiry_github(lambda argv: (asked.append(argv), (0, HEAD))[1]) == (True, 1800432000)
assert asked == [["gh", "api", "-i", "user"]]
assert L.expiry_github(lambda argv: (0, HEAD.replace("08:00:00 UTC", "10:00:00 +0200"))) == (True, 1800432000)
assert L.expiry_github(lambda argv: (0, "HTTP/2.0 200 OK\n\n{}")) == (True, None)          # a login with no expiry
assert L.expiry_github(lambda argv: (0, "HTTP/2.0 200 OK\n\nGithub-Authentication-Token-Expiration: 2027-01-20 08:00:00 UTC")) == (True, None)  # headers only
assert L.expiry_github(lambda argv: (1, "HTTP/2.0 401 Unauthorized")) == (False, None)
tok = Path(tempfile.mkdtemp()) / "drive_token.json"
tok.write_text(json.dumps({"client_id": "i", "client_secret": "SECRET-c", "refresh_token": "SECRET-rt"}), encoding="utf-8")
def google(answer, code=200):
    def form(path, **kw):
        assert path == "/token" and kw == {"client_id": "i", "client_secret": "SECRET-c", "refresh_token": "SECRET-rt", "grant_type": "refresh_token"}, (path, kw)
        return code, answer
    return form
assert L.expiry_drive(NOW, google({"access_token": "SECRET-at", "refresh_token_expires_in": 3 * DAY}), tok) == (True, NOW + 3 * DAY)
assert L.expiry_drive(NOW, google({"access_token": "SECRET-at"}), tok) == (True, None)
assert L.expiry_drive(NOW, google({"error": "invalid_grant"}, 400), tok) == (False, None)
assert L.expiry_drive(NOW, google({}), tok.with_name("no-such")) == (False, None)
assert L.line("Claude", NOW + 20 * DAY, NOW) == "Claude: 20 days left" and L.line("Drive", None, NOW) == "Drive: expiry cannot be read"
assert L.line("GitHub", NOW + 3600, NOW) == "GitHub: 1 day left" and L.line("GitHub", NOW - 1, NOW) == "GitHub: 0 days left"

# 8. 7 days or less: ONE item, once, and no push here (days_tick takes no push); again only for a new expiry
ds = Path(tempfile.mkdtemp()) / "login_days.json"
cards, logged, ok_card = [], [], [True]
def card(it): cards.append(it); return ok_card[0]
def read(exp): return lambda now: {"Claude": (True, exp), "GitHub": (True, None), "Drive": (False, None)}
L.days_tick(NOW, read(NOW + 8 * DAY), card, ds, logged.append)
assert not cards and logged == ["login: Claude: 8 days left", "login: GitHub: expiry cannot be read", "login: Drive: expiry cannot be read"], logged
assert L.days_ok("Claude", NOW, ds) is True and L.days_ok("GitHub", NOW, ds) is True and L.days_ok("Drive", NOW, ds) is None
L.days_tick(NOW + 60, read(NOW + 7 * DAY), card, ds, logged.append)
assert not cards and len(logged) == 3, "read once an hour"
ok_card[0] = False; L.days_tick(NOW + DAY, read(NOW + 8 * DAY), card, ds, logged.append)
assert len(cards) == 1
ok_card[0] = True
L.days_tick(NOW + DAY + 3600, read(NOW + 8 * DAY), card, ds, logged.append)          # the list was unreachable: tried again
L.days_tick(NOW + 2 * DAY, read(NOW + 8 * DAY + 5), card, ds, logged.append)         # the same login, a second's jitter
assert len(cards) == 2 and cards[1] == cards[0], cards
c = cards[0]; assert c["check"] == "login-days:Claude" and "Claude" in c["title_he"] and len(c["steps_he"]) <= 3 and L.days_ok("Claude", NOW + 2 * DAY, ds) is False, c
L.days_tick(NOW + 3 * DAY, read(NOW + 33 * DAY), card, ds, logged.append)            # logged in again: the item's check passes
assert L.days_ok("Claude", NOW + 3 * DAY, ds) is True and len(cards) == 2
L.days_tick(NOW + 27 * DAY, read(NOW + 33 * DAY), card, ds, logged.append)
assert len(cards) == 3 and cards[2]["slug"] != cards[0]["slug"]
L.days_tick(NOW + 28 * DAY, lambda now: {"Claude": (False, None)}, card, ds, logged.append)   # one failed read keeps what was known
assert L.days_ok("Claude", NOW + 28 * DAY, ds) is None and len(cards) == 3
assert "SECRET" not in ds.read_text(encoding="utf-8") + " ".join(logged) + json.dumps(cards)

# 9. the to-do list: the check name is known, the card is one item, and a new login item is not pushed before the daily round
import owner_todo as OT, console_mirror as CM
L.DAYS_STATE = ds
L.days_tick(T0 + 40 * DAY, read(L.time.time() + 2 * DAY), card, ds, logged.append)
assert OT.run_check("login-days:Claude", "o/infra", None) is False
rows, sent = [], []
OT.push = lambda c, it: rows.append(dict(it, status=it.get("status", "open"), created_at=0)) or True
OT.fetch = lambda c, state="open": list(rows)
OT.repo_of = lambda project, cfg=None, reg=None: "o/infra"
CM.conf = lambda: {"url": "http://x", "push_key": "k"}
assert L.days_card(cards[-1]) is True and L.days_card(cards[-1]) is True
assert len(rows) == 1 and rows[0]["check"] == "login-days:Claude" and rows[0]["key"].endswith(cards[-1]["slug"]), rows
assert OT.pings_at_once({"check": "login-days:Claude"}) is False and OT.pings_at_once({"check": "cloud-login"}) is True
print("ok login_watch")
