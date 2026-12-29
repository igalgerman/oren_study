"""#5709: the owner script that removes what the console no longer uses. Fake Cloudflare, fake live site, temp console.json. No network, no real key.
Run: python3 tools/test_owner_script_5709.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "5709_console_cleanup.py"
spec = importlib.util.spec_from_file_location("owner5709", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
P = "/pages/projects/sw-factory"
CONF = {"url": "https://sw-factory.pages.dev", "push_key": "PUSHV", "read_key": "READV", "answer_key": "ANSV", "old_url": "https://o.test", "old_read_key": "ORV", "old_push_key": "OPV"}

class Fake:
    """n older copies, the live one, and one newer (a deploy that runs now)."""
    def __init__(s, n=3, secret=True, stuck=(), info=True):
        s.rows = [{"id": "new", "created_on": "2026-12-30T00:00:00Z"}, {"id": "live", "created_on": "2026-12-29T00:00:00Z"}] + [{"id": f"o{i}", "created_on": f"2026-12-{28 - i % 20:02d}T00:00:00Z"} for i in range(n)]
        s.env = {"CONSOLE_PUSH_KEY": {}, **({m.SECRET: {}} if secret else {})}; s.live, s.log, s.stuck, s.info, s.patch_st, s.move = "live", [], set(stuck), info, 200, False
    def __call__(s, method, path, body=None):
        s.log.append((method, path))
        if (method, path) == ("GET", P):
            if s.move and any(x[0] == "PATCH" for x in s.log): s.live = "new"
            return 200, {"result": {"subdomain": "sw-factory.pages.dev", "canonical_deployment": {"id": s.live}, "deployment_configs": {"production": {"env_vars": dict(s.env)}}}}
        if method == "GET" and path.startswith(P + "/deployments?"):
            pg = int(path.rsplit("page=", 1)[1]); part = s.rows[(pg - 1) * 25:pg * 25]
            if not part: return 400, {}
            return 200, {"result": part, **({"result_info": {"total_pages": -(-len(s.rows) // 25)}} if s.info else {})}
        if method == "PATCH":
            if s.patch_st != 200: return s.patch_st, {}
            assert body == {"deployment_configs": {"production": {"env_vars": {m.SECRET: None}}}}, body
            s.env.pop(m.SECRET, None); return 200, {}
        if method == "DELETE":
            i = path.split("/deployments/")[1].split("?")[0]; assert path.endswith("?force=true")
            if i in s.stuck: return 500, {}
            s.rows = [r for r in s.rows if r["id"] != i]; return 200, {}
        raise AssertionError((method, path))
    def writes(s): return [x for x in s.log if x[0] != "GET"]
    def ids(s): return {r["id"] for r in s.rows}

def setup(conf=CONF):
    t = Path(tempfile.mkdtemp(prefix="t5709-")); cp = t / "console.json"
    if conf is not None: cp.write_text(json.dumps(conf), encoding="utf-8")
    return t, cp
def run(f, t, cp, live=404, **kw):
    lines = []; rc = m.main(call=f, probe=lambda u: live, home=t / "h", tok="fake", conf=cp, out=lines.append, **kw); o = "\n".join(lines)
    assert not any(v in o for v in ("PUSHV", "READV", "ANSV", "ORV", "OPV")), "a key was printed"
    return rc, o

# --check: reads only
t, cp = setup(); f = Fake(); rc, o = run(f, t, cp, check=True)
assert rc == 0 and "Nothing changed" in o and "3 older copies" in o and "for good" in o and not f.writes() and json.loads(cp.read_text()) == CONF and not (t / "h").exists(), o

# the new version is not live yet: refused, nothing changed
for code in (403, 503, 0):
    f = Fake(); rc, o = run(f, t, cp, live=code); assert rc == 1 and "not live yet" in o and not f.writes() and json.loads(cp.read_text()) == CONF, (code, o)

# the real run: the secret, the three fields and only the OLDER copies go; the live one and a newer one stay; a backup first
f = Fake(); rc, o = run(f, t, cp); assert rc == 0 and "3 of 3" in o and "cannot be brought back" in o, o
assert m.SECRET not in f.env and "CONSOLE_PUSH_KEY" in f.env and f.ids() == {"new", "live"}
assert json.loads(cp.read_text()) == {k: v for k, v in CONF.items() if k not in m.FIELDS}, "only the unused fields go; old_url stays (a done check reads it)"
bk = list((t / "h" / "backups" / "5709_console_cleanup").glob("*")); assert len(bk) == 1 and json.loads((bk[0] / "console.json").read_text()) == CONF and len(json.loads((bk[0] / "before.json").read_text())["deployments_before"]) == 5
if sys.platform != "win32": assert (cp.stat().st_mode & 0o077) == 0 and ((bk[0] / "console.json").stat().st_mode & 0o077) == 0, "the files hold keys: owner-only"
# a second run has nothing to do
f.log.clear(); rc, o = run(f, t, cp); assert rc == 0 and "Already done" in o and not f.writes()

# many copies: every page is read, with and without the page count in the answer (23 + 2 = exactly one full page: the page after it answers 400)
for n in (23, 60):
    for info in (True, False):
        t, cp = setup(); f = Fake(n, info=info); rc, o = run(f, t, cp); assert rc == 0 and f"{n} of {n}" in o and f.ids() == {"new", "live"}, (n, info, o)

# a copy that cannot be deleted: exit 2, a second run finishes it
t, cp = setup(); f = Fake(stuck=("o1",)); rc, o = run(f, t, cp); assert rc == 2 and "2 of 3" in o and "Run this again" in o and f.ids() == {"new", "live", "o1"}
f.stuck = set(); rc, o = run(f, t, cp); assert rc == 0 and f.ids() == {"new", "live"}, o

# refusals change nothing; a new version that went live meanwhile = no copy is deleted
t, cp = setup(); f = Fake(); f.patch_st = 403; rc, o = run(f, t, cp); assert rc == 1 and "Nothing changed" in o and json.loads(cp.read_text()) == CONF and len(f.ids()) == 5
t, cp = setup(); f = Fake(); f.move = True; rc, o = run(f, t, cp); assert rc == 2 and "changed meanwhile" in o and len(f.ids()) == 5, o
t, cp = setup(); f = Fake(); f.live = "gone"; rc, o = run(f, t, cp); assert rc == 1 and not f.writes(), "the live copy is not in the list: nothing is guessed"
t, cp = setup(); cp.write_text("{broken"); f = Fake(); rc, o = run(f, t, cp); assert rc == 1 and not f.writes() and cp.read_text() == "{broken"
t, cp = setup(None); f = Fake(); rc, o = run(f, t, cp); assert rc == 0 and not cp.exists() and f.ids() == {"new", "live"}, "no local file: the site part is still done, no file is made"
lines = []; assert m.main(call=Fake(), probe=lambda u: 404, tok="", conf=cp, out=lines.append) == 1 and "No CLOUDFLARE_API_TOKEN" in lines[0]

r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True); assert r.returncode == 2
print("ok #5709 owner script")
