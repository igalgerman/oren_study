# Unit test for ghauth.py (#363 step A: the bots use a GitHub App installation token, own rate-limit budget) with fakes:
#   python tools/runner/test_ghauth.py
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: never the live .runs
import base64, json, shutil, subprocess
from pathlib import Path
import ghauth as A

NOW = 1_800_000_000
CFG = {"github_app_id": 5939551, "github_app_installation_id": 186191764, "github_app_key": "/nowhere/app.pem"}

def b64d(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

# ---------- config ----------
assert A.app_cfg(CFG) == (5939551, 186191764, "/nowhere/app.pem")
assert A.app_cfg({}) is None and A.app_cfg({"github_app_id": 1}) is None, "not set up -> None (owner login)"
assert A.app_cfg({**CFG, "github_app_id": 0}) is None, "0 = off"
print("ok config")

# ---------- JWT ----------
signed = []
def fake_sign(data, key): signed.append((data, key)); return b"SIG"
jwt = A.make_jwt(5939551, "/k.pem", NOW, sign=fake_sign)
h, p, s = jwt.split(".")
assert json.loads(b64d(h)) == {"alg": "RS256", "typ": "JWT"}
pl = json.loads(b64d(p))
assert pl["iss"] == "5939551" and pl["iat"] == NOW - 60 and pl["exp"] <= NOW + 600 and pl["exp"] > NOW, pl   # GitHub: max 10 min, clock skew
assert b64d(s) == b"SIG" and signed == [(f"{h}.{p}".encode(), "/k.pem")]
print("ok JWT header/payload/signature")

# real RS256 with a throwaway key (the owner's key is never in the repo or the cloud)
tmp = Path(tempfile.mkdtemp(prefix="ghauth-key-"))
key = tmp / "fake.pem"
have_ssl = shutil.which("openssl") and subprocess.run(["openssl", "genrsa", "-out", str(key), "2048"], capture_output=True).returncode == 0
if have_ssl:
    j = A.make_jwt(1, str(key), NOW)
    h, p, s = j.split(".")
    (tmp / "data").write_bytes(f"{h}.{p}".encode()); (tmp / "sig").write_bytes(b64d(s))
    subprocess.run(["openssl", "rsa", "-in", str(key), "-pubout", "-out", str(tmp / "pub.pem")], capture_output=True, check=True)
    v = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(tmp / "pub.pem"), "-signature", str(tmp / "sig"), str(tmp / "data")], capture_output=True, text=True)
    assert v.returncode == 0 and "Verified OK" in v.stdout, v
    import sys
    saved = {k: sys.modules.pop(k) for k in list(sys.modules) if k.startswith("cryptography")}
    sys.modules["cryptography"] = None                              # no `cryptography` installed -> the openssl CLI signs
    try: sig2 = A.sign_rs256(f"{h}.{p}".encode(), str(key))
    finally: del sys.modules["cryptography"]; sys.modules.update(saved)
    assert sig2 == b64d(s), "openssl fallback gives the same RS256 signature (PKCS#1 v1.5 is deterministic)"
    print("ok real RS256 signature verifies (cryptography and openssl)")
else:
    print("skip real RS256 (no openssl)")

# ---------- token: mint, cache, refresh, fallback ----------
posts = []
def fake_post(url, jwt):
    posts.append((url, jwt))
    return {"token": f"ghs_tok{len(posts)}", "expires_at": "2027-01-15T08:00:00Z"}
EXP = A.parse_time("2027-01-15T08:00:00Z")
assert A.parse_time("1970-01-01T01:00:00Z") == 3600 and A.parse_time("junk") == 0
t0 = EXP - 3600                                                    # token fresh: 1 h left
tok = A.token(CFG, now=t0, post=fake_post, sign=fake_sign)
assert tok == "ghs_tok1" and posts[0][0] == "https://api.github.com/app/installations/186191764/access_tokens", posts
assert A.token(CFG, now=t0 + 60, post=fake_post, sign=fake_sign) == "ghs_tok1" and len(posts) == 1, "cached: no new mint"
assert json.loads(A.TOKEN_FILE.read_text())["token"] == "ghs_tok1", "shared by runner/watchdog/panel processes"
assert A.token(CFG, now=EXP - 300, post=fake_post, sign=fake_sign) == "ghs_tok2" and len(posts) == 2, "refresh before the 1 h expiry"
assert A.token({}, now=t0, post=fake_post, sign=fake_sign) == "" and len(posts) == 2, "no App set up -> '' (owner login), no mint"
os.environ["OREN_NO_APP_MINT"] = "1"                                       # #862: the merge workflow brings its own App token: never mint, never touch a key file
assert A.token(CFG, now=t0 + 99999, post=fake_post, sign=fake_sign) == "" and len(posts) == 2, "OREN_NO_APP_MINT -> no mint"
del os.environ["OREN_NO_APP_MINT"]

A.TOKEN_FILE.unlink()
def bad_post(url, jwt): raise OSError("HTTP 401 Bad credentials")
NOSLEEP = lambda s_: None
assert A.token(CFG, now=t0, post=bad_post, sign=fake_sign, sleep=NOSLEEP) == "", "a failed mint never breaks gh: owner login"
assert "401" in A.LOG.read_text() and "SIG" not in A.LOG.read_text()
assert A.token(CFG, now=t0 + 60, post=fake_post, sign=fake_sign) == "" and len(posts) == 2, "after a failure: back off, no mint storm"
assert A.token(CFG, now=t0 + A.BACKOFF + 1, post=fake_post, sign=fake_sign) == "ghs_tok3", "tries again after the back-off"
def no_key(data, key): raise FileNotFoundError(key)
A.TOKEN_FILE.unlink()
assert A.token(CFG, now=t0 + 9999, post=fake_post, sign=no_key, sleep=NOSLEEP) == "", "missing key file (cloud) -> owner login"
print("ok token mint / cache / refresh / fallback")

# ---------- #912: the mint is retried 3 times, and one process mints (lock) ----------
A.TOKEN_FILE.unlink(missing_ok=True); tries, waits = [], []
def flaky_post(url, jwt):
    tries.append(1)
    if len(tries) < 3: raise OSError("HTTP 502")
    return {"token": "ghs_retry", "expires_at": "2027-01-15T08:00:00Z"}
assert A.token(CFG, now=t0, post=flaky_post, sign=fake_sign, sleep=waits.append) == "ghs_retry" and len(tries) == 3 and len(waits) == 2, (tries, waits)
assert not A.LOCK_FILE.exists(), "the lock is released"
A.TOKEN_FILE.unlink(); tries.clear()
def dead_post(url, jwt): tries.append(1); raise OSError("HTTP 502")
assert A.token(CFG, now=t0, post=dead_post, sign=fake_sign, sleep=NOSLEEP) == "" and len(tries) == A.MINT_TRIES, "3 tries, then the owner login"
# parallel processes: the lock holder mints, the others wait and take its token (one mint, not 8 to 11)
A.TOKEN_FILE.unlink(); A.LOCK_FILE.write_text("")           # another process holds the lock
mints = []
def other_mints(sec):                                        # while we wait, the holder writes its token and releases
    A._write({"token": "ghs_holder", "expires_at": EXP}); mints.append(1)
assert A.token(CFG, now=t0, post=fake_post, sign=fake_sign, sleep=other_mints) == "ghs_holder" and len(posts) == 3, "waited for the holder's token: no second mint"
A.LOCK_FILE.unlink(missing_ok=True)
A.TOKEN_FILE.unlink(); A.LOCK_FILE.write_text(""); os.utime(A.LOCK_FILE, (t0 - 1000, t0 - 1000))
_t = A.time.time; A.time.time = lambda: t0
assert A.token(CFG, now=t0, post=fake_post, sign=fake_sign, sleep=NOSLEEP) == "ghs_tok4", "a dead (stale) lock is taken over"
A.time.time = _t
print("ok #912 mint retried 3 times, one mint under the lock")

# ---------- apply: only gh commands get the App token ----------
A.TOKEN_FILE.write_text(json.dumps({"token": "ghs_live", "expires_at": NOW + 3600}))
tk = lambda: A.token(CFG, now=NOW, post=fake_post, sign=fake_sign)
e = {"PATH": "x"}; A.apply(["gh", "issue", "list"], e, tok=tk)
assert e["GH_TOKEN"] == "ghs_live"
e = {"PATH": "x"}; A.apply(["claude", "-p", "hi"], e, tok=tk)
assert "GH_TOKEN" not in e, "Claude sessions keep the owner's login"
e = {"PATH": "x"}; A.apply(["git", "push"], e, tok=tk)
assert "GH_TOKEN" not in e
e = {"GH_TOKEN": "old", A.OWNER: "1"}; A.apply(["gh", "api", "rate_limit"], e, tok=tk)
assert "GH_TOKEN" not in e and A.OWNER not in e, "OWNER marker: this call runs as the owner (dashboard owner budget)"
e = {}; A.apply(["gh", "issue", "list"], e, tok=lambda: "")
assert "GH_TOKEN" not in e, "no App token -> owner login"
print("ok apply: gh only, owner marker")

# ---------- #1148: inside a watchdog tick a failing mint tries ONCE and never sleeps (retry waits made a tick take 9+ s on a PC with an App config) ----------
import ghcache
for f in (A.TOKEN_FILE,): 
    try: f.unlink()
    except OSError: pass
slept, tries = [], []
def bad_post(url, jwt): tries.append(1); raise OSError("offline")
ghcache._TICK.cap = 2
try: assert A.token(CFG, now=NOW, post=bad_post, sign=fake_sign, sleep=slept.append) == ""
finally: ghcache._TICK.cap = None
assert len(tries) == 1 and slept == [], f"tick: {len(tries)} mint tries, sleeps {slept}"
try: A.TOKEN_FILE.unlink()
except OSError: pass
tries.clear(); assert A.token(CFG, now=NOW, post=bad_post, sign=fake_sign, sleep=slept.append) == "" and len(tries) == A.MINT_TRIES, "outside a tick: unchanged (#912)"
try: A.TOKEN_FILE.unlink()
except OSError: pass
print("ok #1148: tick mint is one try, no sleep")
A.RUNS.mkdir(parents=True, exist_ok=True); A.LOCK_FILE.write_text("x"); slept.clear(); ghcache._TICK.cap = 2
try: assert A.token(CFG, now=NOW, post=bad_post, sign=fake_sign, sleep=slept.append) == "" and slept == [], f"tick waited for the mint lock: {slept}"
finally: ghcache._TICK.cap = None; A.LOCK_FILE.unlink()
print("ok #1148: tick never waits for the mint lock")
# #2033: apply() hands the caller's loaded cfg to token() (no config.toml re-parse per gh call); active() is gone (unused)
_got = []; _rt = A.token; A.token = lambda cfg=None, **k: _got.append(cfg) or "t"
try: A.apply(["gh", "x"], {"PATH": "x"}, cfg=CFG)
finally: A.token = _rt
assert _got == [CFG] and not hasattr(A, "active")

# ---------- #2780: a failed refresh never drops a token that is still valid ----------
def _boom(url, jwt): raise OSError("mint down")
A._write({"token": "T-OLD", "expires_at": NOW + 300})            # inside REFRESH (600 s) but still valid
assert A.token(CFG, now=NOW, post=_boom, sign=fake_sign, sleep=lambda s: None) == "T-OLD", "failed refresh must return the still-valid token"
assert A._read().get("token") == "T-OLD", "the cached token stays in the file"
assert A.token(CFG, now=NOW + 10, post=_boom, sign=fake_sign, sleep=lambda s: None) == "T-OLD", "during the backoff the valid token is still used"
assert A.token(CFG, now=NOW + 400, post=_boom, sign=fake_sign, sleep=lambda s: None) == "", "expired + mint failing = no token"
print("ok #2780 valid token kept on a failed refresh")
