"""#2635: the owner script that saves the read-only Cloudflare token + the D1 meter reader. Fake token, fake Cloudflare, no network, no real token.
Run: python3 tools/test_owner_script_2635.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
def load(name, p):
    s = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
SCRIPT = HERE / "owner_scripts" / "2635_cf_read_token.py"
S = load("o2635", SCRIPT); M = load("d1m", HERE / "d1_meter.py")
TOK = "FAKETOKEN_" + "x" * 30
assert S.NAME == M.TOKEN_FILE, "script and meter use the same file"

def run(home, tok=TOK, ok=True, **kw):
    lines = []; asked = []
    rc = S.main(home=home, getkey=lambda p: (asked.append(p), tok)[1], verify=lambda t: ok, out=lines.append, **kw)
    return rc, "\n".join(lines), asked

h = Path(tempfile.mkdtemp()); rc, o, asked = run(h, check=True)
assert rc == 0 and not list(h.rglob("*")) and not asked and "Nothing changed" in o and TOK not in o, o
rc, o, asked = run(h); f = h / "cf_read.token"
assert rc == 0 and f.read_text().strip() == TOK and TOK not in o and o.index("Backup") < o.index("Done") and "--revoke" in o, o
if os.name == "posix": assert oct(f.stat().st_mode & 0o777) == "0o600"
assert [p for p in h.rglob("*") if p.is_file() and TOK in p.read_text()] == [f], "only the token file holds the token"
assert S.holds_token(f)
rc, o, asked = run(h); assert rc == 0 and "already holds" in o and not asked and TOK not in o
for label, kw in (("not a token", dict(tok="short")), ("empty", dict(tok="")), ("cloudflare refuses", dict(ok=False))):
    h2 = Path(tempfile.mkdtemp()); rc, o, _ = run(h2, **kw)
    assert rc == 1 and "Nothing changed" in o and not list(h2.rglob("*")), (label, o)
h3 = Path(tempfile.mkdtemp()); (h3 / "cf_read.token").write_text("junk"); rc, o, asked = run(h3); assert rc == 1 and not asked and (h3 / "cf_read.token").read_text() == "junk"
rc, o, _ = run(h, check=True, revoke=True); assert rc == 0 and f.exists() and "would delete" in o
rc, o, _ = run(h, revoke=True); assert rc == 0 and not f.exists()
rc, o, _ = run(h, revoke=True); assert rc == 0 and "already revoked" in o
seen = []; S.http_get = lambda url, tok: (seen.append(url), (200, {"result": {"status": "active"}}))[1]
assert S.verify_live(TOK) and all("tokens/verify" in u for u in seen)
S.http_get = lambda url, tok: (401, None); assert not S.verify_live(TOK)

# ---- the meter: one line, read only, fake token ----
h = Path(tempfile.mkdtemp()); t, rc = M.line(h); assert rc == 1 and "no token" in t
(h / "cf_read.token").write_text(TOK + "\n"); sent = []
def fake(body, tok): sent.append((body, tok)); return 200, {"data": {"viewer": {"accounts": [{"d1AnalyticsAdaptiveGroups": [{"sum": {"rowsRead": 1500, "rowsWritten": 7}}, {"sum": {"rowsRead": 500, "rowsWritten": 3}}]}]}}}
t, rc = M.line(h, fake, now=1_800_000_000); assert rc == 0 and t == "D1 rows_read last 24h: 2000 (rows_written 10)" and TOK not in t, t
b, tok = sent[0]; assert tok == TOK and b["variables"]["s"] < b["variables"]["e"] and "mutation" not in b["query"].lower()
t, rc = M.line(h, lambda b, k: (403, {"errors": []})); assert rc == 1 and "no usable answer" in t
src = (HERE / "d1_meter.py").read_text()
assert not re.search(r'"(PUT|PATCH|DELETE)"', src.split('"""', 2)[2]) and "mutation" not in M.QUERY.lower() and src.count("urlopen(") == 1, "read only: one query call"
# ---- flags ----
env = {**os.environ, "OREN_HOME": tempfile.mkdtemp()}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 0 and "Nothing changed" in r.stdout and not list(Path(env["OREN_HOME"]).rglob("*")), r
r = subprocess.run([sys.executable, str(HERE / "d1_meter.py")], capture_output=True, text=True, env=env); assert r.returncode == 1 and "no token" in r.stdout
# registry: secret + owner-only (script_gate never auto-runs it) and a seed card with at most 3 Hebrew steps
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = _load_registry(HERE / "owner_scripts" / "registry"); e = [x for x in reg if x["id"] == "2635"][0]
assert e["file"] == SCRIPT.name and e["secret"] is True and e["kind"] == "owner-only" and e["reason"] == "secret" and e["status"] in ("pending", "done", "blocked", "retired")
seed = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text()) if x.get("issue") == 2635][0]
assert 1 <= len(seed["steps_he"]) <= 3 and seed["check"] == "cf-read-token" and all(re.search(r"[א-ת]", s) for s in seed["steps_he"])
assert not any(s.split("ואז ")[-1].startswith("python3") or ": python3" in s or s.startswith("python3") or "python3 " in s for s in seed["steps_he"]), "#2431: python3 is the broken Store alias on the PC"
print("ok #2635 owner script (cf read token) + d1 meter")
