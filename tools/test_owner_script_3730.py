"""#3730: owner script that gives the console its own Pages project + D1 database, makes and sets every key (never printed), switches console.json only after the new site answers,
keeps the old url / read key, copies once, and has --check / --undo / exit 2 on an unknown flag. Fake Cloudflare, fake probe, fake deploy, temp console.json. No network.
Run: python3 tools/test_owner_script_3730.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "3730_console_project.py"
spec = importlib.util.spec_from_file_location("owner3730", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

OLD = {"url": "https://oren-game.pages.dev", "push_key": "OLDPUSH", "read_key": "OLDREAD", "projects": [{"name": "x", "repo": "o/r"}]}
class Fake:
    def __init__(self, project=False, db=False, sub="sw-factory.pages.dev", token_ok=True):
        self.project, self.db, self.sub, self.log, self.patch = project, db, sub, [], None
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if path == "/pages/projects/sw-factory" and method == "GET":
            return (200, {"result": {"subdomain": self.sub}}) if self.project else (404, {})
        if path == "/pages/projects" and method == "POST": self.project = True; return 200, {"result": {"subdomain": self.sub}}
        if path.startswith("/d1/database?name="): return 200, {"result": [{"name": "sw-factory", "uuid": "DBID"}] if self.db else []}
        if path == "/d1/database" and method == "POST": self.db = True; return 200, {"result": {"uuid": "DBID"}}
        if method == "PATCH": self.patch = body; return 200, {}
        raise AssertionError((method, path))

def setup(conf=OLD):
    t = Path(tempfile.mkdtemp(prefix="t3730-")); cp = t / "console.json"
    if conf is not None: cp.write_text(json.dumps(conf), encoding="utf-8")
    return t, cp
def run(f, cp, home, **kw):
    lines, disp = [], []
    live = kw.pop("live", True)
    copies = []
    kw.setdefault("copy", lambda c: copies.append(dict(c)) or (0, "Copied once: 1 questions, 2 updates, 3 to-dos."))
    rc = m.main(call=f, dispatch=lambda: disp.append(1) or (204, None), probe=lambda u, k: 200 if live else 503, vapid=lambda: {"VAPID_PUBLIC_KEY": "PUB" + "p" * 20, "VAPID_PRIVATE_KEY": "PRIV" + "q" * 20},
                home=home, tok="fake", conf=cp, wait=0, tries=1, out=lines.append, **kw)
    return rc, "\n".join(lines), disp, copies

# --check: reads only, changes nothing (no project, no database, no file, no backup, no deploy)
t, cp = setup(); before = cp.read_text(); f = Fake(); rc, o, d, cps = run(f, cp, t / "h", check=True)
assert rc == 0 and "Nothing changed" in o and [x[0] for x in f.log] == ["GET", "GET"] and not d and not cps and cp.read_text() == before and not (t / "h").exists(), (o, f.log)

# the real run
t, cp = setup(); f = Fake(); rc, o, d, cps = run(f, cp, t / "h")
assert rc == 0 and d == [1], o
env = f.patch["deployment_configs"]["production"]["env_vars"]; db = f.patch["deployment_configs"]["production"]["d1_databases"]
assert db == {"DB": {"id": "DBID"}}, db
assert set(env) == {"CONSOLE_PUSH_KEY", "CONSOLE_READ_KEY", "CONSOLE_ANSWER_KEY", "FACTORY_READ_KEY", "JOURNAL_READ_KEY", "JOURNAL_ADD_KEY", "CONSOLE_SIGN_KEY", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"}, set(env)
assert all(v["type"] == "secret_text" and len(v["value"]) >= 20 for v in env.values()) and len({v["value"] for v in env.values()}) == len(env), "every key is a long, different secret"
c = json.loads(cp.read_text())
assert c["url"] == "https://sw-factory.pages.dev" and c["old_url"] == OLD["url"] and c["old_read_key"] == "OLDREAD" and c["projects"] == OLD["projects"], c
assert c["push_key"] == env["CONSOLE_PUSH_KEY"]["value"] and c["read_key"] == env["CONSOLE_READ_KEY"]["value"] and c["factory_key"] == env["FACTORY_READ_KEY"]["value"]
assert c["journal_read_key"] == env["JOURNAL_READ_KEY"]["value"] and c["journal_add_key"] == env["JOURNAL_ADD_KEY"]["value"] and c["answer_key"] == env["CONSOLE_ANSWER_KEY"]["value"]
assert "sign_key" not in json.dumps(c) and env["CONSOLE_SIGN_KEY"]["value"] not in cp.read_text() and "PRIV" not in cp.read_text(), "the sign key and the VAPID private key stay on the site only"
for v in env.values(): assert v["value"] not in o, "a key was printed"
assert c["old_push_key"] == "OLDPUSH", "the old push key is kept: the watchdog posts merge receipts of taps given on the old site there"
assert "מה נשאר לעשות אצלך" in o and "התראות" in o and "https://sw-factory.pages.dev/mcp" in o and "מסך הבית" in o, "the last lines tell him (Hebrew) to open the new address, add it to the home screen, turn notifications on and re-point the connector"
assert "https://sw-factory.pages.dev" in o and "Copied once" in o and "--undo" in o and "console_copy.py --live" in o
assert cps and cps[0]["url"] == "https://sw-factory.pages.dev" and cps[0]["old_url"] == OLD["url"], "the copy runs after the switch, with both addresses"
bk = list((t / "h" / "backups" / "3730_console_project").glob("*/console.json")); assert len(bk) == 1 and json.loads(bk[0].read_text()) == OLD
assert (cp.stat().st_mode & 0o077) == 0 or sys.platform == "win32", "console.json holds keys: owner-only file"

# a second run: already done, nothing changed
f2 = Fake(project=True, db=True); rc, o2, d2, cps2 = run(f2, cp, t / "h")
assert rc == 0 and "Already done" in o2 and not d2 and f2.patch is None and json.loads(cp.read_text()) == c

# --undo puts the old console.json back; --undo --check changes nothing
rc, o3, _, _ = run(f2, cp, t / "h", undo=True, check=True); assert rc == 0 and json.loads(cp.read_text()) == c and "Nothing changed" in o3
rc, o3, _, _ = run(f2, cp, t / "h", undo=True); assert rc == 0 and json.loads(cp.read_text()) == OLD, o3
t2, cp2 = setup(); rc, o3, _, _ = run(Fake(), cp2, t2 / "h", undo=True); assert rc == 1 and "No backup" in o3

# the new site does not answer in time: console.json stays the old one (the watchdog keeps pushing to the old site), the exit code says half-way
t, cp = setup(); f = Fake(); rc, o, d, cps = run(f, cp, t / "h", live=False)
assert rc == 2 and json.loads(cp.read_text()) == OLD and not cps and "old site still works" in o
# a rerun after that reuses the project and database (no second create)
f.log.clear(); rc, o, d, cps = run(f, cp, t / "h")
assert rc == 0 and not any(x[0] == "POST" for x in f.log) and json.loads(cp.read_text())["url"] == "https://sw-factory.pages.dev"

# a taken name: the real address (with Cloudflare's suffix) is what gets written
t, cp = setup(); rc, o, d, cps = run(Fake(sub="sw-factory-9x2.pages.dev"), cp, t / "h"); assert rc == 0 and json.loads(cp.read_text())["url"] == "https://sw-factory-9x2.pages.dev" and "sw-factory-9x2.pages.dev" in o

# refusals change nothing: no token, no old console.json, unreadable Cloudflare, copy failure
t, cp = setup(None); rc, o, d, _ = run(Fake(), cp, t / "h"); assert rc == 1 and "Nothing changed" in o and not d and not cp.exists()
class Bad(Fake):
    def __call__(self, method, path, body=None): return (403, {})
t, cp = setup(); rc, o, d, _ = run(Bad(), cp, t / "h"); assert rc == 1 and not d and json.loads(cp.read_text()) == OLD and not (t / "h").exists()
t, cp = setup(); rc, o, d, _ = run(Fake(), cp, t / "h", copy=lambda c: (1, "Not copied: the old site could not be read")); assert rc == 2 and json.loads(cp.read_text())["url"] == "https://sw-factory.pages.dev" and "again" in o

r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True); assert r.returncode == 2
print("ok #3730 owner script")
