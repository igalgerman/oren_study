"""#3321 / #3716: the owner script turns the Dot DO switch (<private folder>/dot/relay_owner_order) on, --undo turns it off, --check changes nothing,
backup first, an unexpected file = nothing changed, an unknown flag exits 2, no secret is printed. The expected switch state is read by the
runner's own reader (dot_do.switch), not by the script. Run: python3 tools/test_owner_script_3321.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runner")); import dot_do, dot_answerer
SCRIPT = HERE / "owner_scripts" / "3321_dot_powers.py"
spec = importlib.util.spec_from_file_location("owner3321", SCRIPT)
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def home(content=None):
    h = Path(tempfile.mkdtemp(prefix="t3321-"))
    if content is not None: (h / "dot").mkdir(); (h / "dot" / "relay_owner_order").write_text(content, encoding="utf-8")
    return h
def sw(h): return h / "dot" / "relay_owner_order"
def run(h, *a, **k):
    out = []; rc = S.main(*a, home=h, out=out.append, **k); return rc, "\n".join(out)
tmp = Path(tempfile.mkdtemp(prefix="bk3321-"))

# no file: --check changes nothing (no file, no folder, no backup), the switch reads off
h = home(); rc, o = run(h, check=True, backup_dir=tmp / "c")
assert rc == 0 and "Nothing changed" in o and not (h / "dot").exists() and not (tmp / "c").exists() and dot_do.switch(h) == (False, 0), o
# real run: on, default cap 3, backup first, the undo is printed
rc, o = run(h, backup_dir=tmp / "a")
assert rc == 0 and dot_do.switch(h) == (True, 3) and "Backup" in o and "--undo" in o and (tmp / "a").is_dir(), o
# again: already on, nothing changed, no new backup
rc, o = run(h, backup_dir=tmp / "b"); assert rc == 0 and "Already" in o and not (tmp / "b").exists() and dot_do.switch(h) == (True, 3)
# --check when already on / --undo --check: nothing changes
rc, o = run(h, check=True, undo=True, backup_dir=tmp / "d"); assert rc == 0 and dot_do.switch(h) == (True, 3) and not (tmp / "d").exists()
# --undo: off again, backup of the on file first, the cap stays for the next time
rc, o = run(h, undo=True, backup_dir=tmp / "u"); assert rc == 0 and dot_do.switch(h) == (False, 0), o
assert json.loads((tmp / "u" / "relay_owner_order").read_text(encoding="utf-8")) == {"on": True, "daily_cap": 3}
assert json.loads(sw(h).read_text(encoding="utf-8")) == {"on": False, "daily_cap": 3}
rc, o = run(h, undo=True, backup_dir=tmp / "u2"); assert rc == 0 and "Already" in o and not (tmp / "u2").exists()
# undo with no file at all: already off, no file made
h2 = home(); rc, o = run(h2, undo=True, backup_dir=tmp / "u3"); assert rc == 0 and not (h2 / "dot").exists() and not (tmp / "u3").exists()
# an existing switch off with a cap of 5: on keeps the cap
h3 = home('{"on": false, "daily_cap": 5}'); rc, o = run(h3, backup_dir=tmp / "k"); assert rc == 0 and dot_do.switch(h3) == (True, 5)
# unexpected file: nothing changes, no backup (both directions)
for n, bad in enumerate(("[[[", "[]", '{"on": "yes"}', '{"on": true, "daily_cap": -1}', '{"on": true, "daily_cap": true}', '{"on": false, "daily_cap": 3, "x": 1}', '{"daily_cap": 3}', "")):
    for undo in (False, True):
        hb = home(bad); rc, o = run(hb, undo=undo, backup_dir=tmp / f"z{n}{undo}")
        assert rc == 1 and sw(hb).read_text(encoding="utf-8") == bad and not (tmp / f"z{n}{undo}").exists() and "Nothing changed" in o, (bad, rc, o)
# a folder where the file should be: nothing changed
hd = home(); (hd / "dot").mkdir(); sw(hd).mkdir(); rc, o = run(hd, backup_dir=tmp / "dir"); assert rc == 1 and not (tmp / "dir").exists()
# a write that fails is rolled back (the old file is back)
h4 = home('{"on": false, "daily_cap": 2}'); real = S.write
def boom(p, d): real(p, {"on": False, "daily_cap": 99})        # a write that does not read back as asked
S.write = boom
try: rc, o = run(h4, backup_dir=tmp / "rb")
finally: S.write = real
assert rc == 1 and json.loads(sw(h4).read_text(encoding="utf-8")) == {"on": False, "daily_cap": 2} and "restored" in o, o
# no secret: a file with extra content is refused and its content is never printed
hs = home('{"on": false, "token": "SECRET-VALUE-123"}'); rc, o = run(hs, backup_dir=tmp / "sec"); assert rc == 1 and "SECRET-VALUE-123" not in o
rc, o = run(home('{"on": false, "daily_cap": 2}'), backup_dir=tmp / "sec2"); assert rc == 0 and "SECRET" not in o
# as a program: unknown flag exits 2 before any change; --check exits 0; --help works
h5 = home(); r = lambda *f: subprocess.run([sys.executable, str(SCRIPT), *f], capture_output=True, text=True, env={"OREN_HOME": str(h5), "PATH": ""})
assert r("--bogus").returncode == 2 and r("--check", "--bogus").returncode == 2 and r("--off").returncode == 2 and not (h5 / "dot").exists()
x = r("--check"); assert x.returncode == 0 and "Nothing changed" in x.stdout and not (h5 / "dot").exists(), x.stdout + x.stderr
x = r(); assert x.returncode == 0 and dot_do.switch(h5) == (True, 3), x.stdout + x.stderr   # real run through the program, OREN_HOME as the private folder
x = r("--undo"); assert x.returncode == 0 and dot_do.switch(h5) == (False, 0)
# ---- #3354 the same script installs / removes the Dot answerer (switch + read-only profile) ----
def ans(h): return h / "dot" / "answerer"
def prof(h): return h / "dot" / "answerer_profile.json"
check_only = lambda h, **k: run(h, check=True, **k)
assert S.PROFILE == {"tools": dot_answerer.TOOLS, "model": dot_answerer.MODEL, "timeout_s": dot_answerer.TIMEOUT_S} and dot_answerer.profile_problems(S.PROFILE) == [], "the script writes exactly the profile the runner accepts"
ha = home(); rc, o = check_only(ha, backup_dir=tmp / "a1")
assert rc == 0 and "answerer switch: OFF" in o and "DO switch: OFF" in o and "Nothing changed" in o and not (ha / "dot").exists() and not (tmp / "a1").exists(), o
rc, o = run(ha, backup_dir=tmp / "a2"); assert rc == 0 and dot_answerer.enabled(ha)[0] == S.PROFILE and dot_do.switch(ha) == (True, 3), o
rc, o = check_only(ha, backup_dir=tmp / "a3"); assert rc == 0 and "answerer switch: ON, profile installed" in o and "DO switch: ON" in o and "Already" in o, o
rc, o = run(ha, undo=True, backup_dir=tmp / "a4")
assert rc == 0 and dot_answerer.enabled(ha)[0] is None and not prof(ha).exists() and dot_do.switch(ha) == (False, 0) and json.loads(ans(ha).read_text(encoding="utf-8")) == {"on": False}, o
assert json.loads((tmp / "a4" / "answerer_profile.json").read_text(encoding="utf-8")) == S.PROFILE and (tmp / "a4" / "answerer").is_file(), "the profile and the switch are backed up first"
rc, o = run(ha, undo=True, backup_dir=tmp / "a5"); assert rc == 0 and "Already" in o and not (tmp / "a5").exists()
# the owner already ran the old script (DO on, no answerer): the new run adds only the answerer and keeps the DO cap
hb = home('{"on": true, "daily_cap": 7}'); rc, o = run(hb, backup_dir=tmp / "b1"); assert rc == 0 and dot_do.switch(hb) == (True, 7) and dot_answerer.enabled(hb)[0] == S.PROFILE, o
# a widened profile is replaced by the canonical one on ON, and removed on undo; the runner would have refused the widened one
hw = home(); (hw / "dot").mkdir(exist_ok=True); w = dict(S.PROFILE, tools=S.PROFILE["tools"] + ["Write"]); prof(hw).write_text(json.dumps(w)); ans(hw).write_text('{"on": true}')
assert dot_answerer.enabled(hw)[0] is None; rc, o = run(hw, backup_dir=tmp / "w1"); assert rc == 0 and dot_answerer.enabled(hw)[0] == S.PROFILE, o
# an unexpected answerer file: nothing changes, nothing is backed up, both directions, and the content is not printed
for n, (f, bad) in enumerate(((ans, "[["), (ans, '{"on": true, "x": "SECRET-ANS-1"}'), (ans, '{"on": "yes"}'), (prof, "junk"), (prof, '{"tools": []}'), (prof, '{"tools": [], "model": "x", "timeout_s": 1, "env": "SECRET-ANS-2"}'))):
    for undo in (False, True):
        hx = home('{"on": false, "daily_cap": 3}'); f(hx).write_text(bad, encoding="utf-8"); rc, o = run(hx, undo=undo, backup_dir=tmp / f"x{n}{undo}")
        assert rc == 1 and f(hx).read_text(encoding="utf-8") == bad and not (tmp / f"x{n}{undo}").exists() and "SECRET" not in o and "Nothing changed" in o, (bad, rc, o)
# a write of the answerer files that fails is rolled back to the old state (DO switch too)
h6 = home('{"on": false, "daily_cap": 2}'); real = S.write; calls = []
def flaky(p, d):
    calls.append(p.name)
    if p.name == "answerer_profile.json": raise OSError("disk full")
    real(p, d)
S.write = flaky
try: rc, o = run(h6, backup_dir=tmp / "f1")
finally: S.write = real
assert rc == 1 and "restored" in o and json.loads(sw(h6).read_text(encoding="utf-8")) == {"on": False, "daily_cap": 2} and not ans(h6).exists() and not prof(h6).exists(), o
# as a program: --check shows both switches and changes nothing; the real run and --undo go through OREN_HOME
h7 = home(); r7 = lambda *f: subprocess.run([sys.executable, str(SCRIPT), *f], capture_output=True, text=True, env={"OREN_HOME": str(h7), "PATH": ""})
x = r7("--check"); assert x.returncode == 0 and "DO switch" in x.stdout and "answerer switch" in x.stdout and not (h7 / "dot").exists(), x.stdout + x.stderr
x = r7(); assert x.returncode == 0 and dot_answerer.enabled(h7)[0] is not None and dot_do.switch(h7)[0], x.stdout + x.stderr
x = r7("--undo"); assert x.returncode == 0 and dot_answerer.enabled(h7)[0] is None and not dot_do.switch(h7)[0] and not prof(h7).exists()
assert r7("--bogus").returncode == 2

# registered as owner-only with a KEEP reason
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = {e["id"]: e for e in _load_registry(HERE / "owner_scripts" / "registry")}
e = reg["3321"]; assert e["file"] == "3321_dot_powers.py" and e["kind"] == "owner-only" and e["status"] in ("pending", "done", "blocked", "retired") and e["reason"] in ("settings", "privacy"), e
# the to-do item and its done check read the same switch
todo = {i["slug"]: i for i in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8"))}
t = todo["dot-do-on"]; assert t["check"] == "dot-do-on" and t["issue"] == 3321 and 1 <= len(t["steps_he"]) <= 3 and "--only 3321" in " ".join(__import__("owner_todo").expand_steps(t["steps_he"])), t
print("ok #3321 / #3354 dot powers owner script")
