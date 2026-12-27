"""#2547: the permanent owner runner tools/owner_run.py. Fake registry + fake scripts: check table, stop on failed check, one y/n, order, secret steps
prompted apart, stop at first failure, done marks, nothing pending, one undo, the 2 h alarm. Plus the REAL registry: every script of tools/owner_scripts/
is registered (an unregistered script fails CI), owner-only has a KEEP reason, 2425 2055 1732 1858 are owner-only, secrets are owner-only.
Run: python3 tools/test_owner_run.py"""
import json, os, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R

def setup(fail_check=None, fail_apply=None, extra=None, reg=None):
    t = Path(tempfile.mkdtemp(prefix="t2547-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; (root / "tools/runner").mkdir(parents=True); home = t / "home"; home.mkdir()
    (root / "CLAUDE.md").write_text("orig\n", encoding="utf-8")
    for n in ("1", "2", "3", "4"):
        (sd / f"{n}_x.py").write_text(
            "import sys,os\nfrom pathlib import Path\n"
            f"if '--check' in sys.argv: sys.exit({1 if fail_check == n else 0})\n"
            f"Path('CLAUDE.md').write_text('changed by {n}\\n'); Path('tools/runner/config.local.toml').write_text('x')\n"
            f"print('Done. Undo: copy back'); open('log','a').write('{n}');open('orenhome','w').write(os.environ.get('OREN_HOME',''));sys.exit({1 if fail_apply == n else 0})\n", encoding="utf-8")
    E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "agent", "added": "2026-12-06T00:00:00Z"}, **k)
    reg = reg or [E("1"), E("2", kind="owner-only", reason="settings"), E("3", status="blocked", note="later"), E("4", kind="owner-only", reason="secret", secret=True)]
    (sd / "registry.json").write_text(json.dumps({"scripts": reg}), encoding="utf-8")
    return t, sd, root, home

def go(t, sd, root, home, answers=("y", "y"), check=False):
    asked = []; ran = []; ans = list(answers)
    def run(p, flags, cwd, env=None, interactive=False):
        ran.append((p.name, tuple(flags), interactive)); return R.run_script(p, flags, cwd, env)
    rc = R.main(check=check, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: asked.append(q) or (ans.pop(0) if ans else "n"), run=run)
    return rc, asked, ran

# ok: checks of ALL pending (blocked skipped), ONE question for the batch (1, 2), then the secret (4) as its own question, in registry order, one backup folder
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home)
assert rc == 0 and len(asked) == 2 and "1, 2" in asked[0] and "Secret step 4" in asked[1], (rc, asked)
assert [(n, f) for n, f, _ in ran] == [("1_x.py", ("--check",)), ("2_x.py", ("--check",)), ("4_x.py", ("--check",)), ("1_x.py", ()), ("2_x.py", ()), ("4_x.py", ())], ran
assert ran[-1][2] is True and ran[3][2] is False          # only the secret script is interactive
folders = list((t / "bak").glob("owner-run-*")); assert len(folders) == 1
assert (root / "log").read_text() == "124"
assert (root / "orenhome").read_text() == os.environ.get("OREN_HOME", ""), "#3972: scripts find the private folder through OREN_HOME: never redirected"
assert (root / "CLAUDE.md").read_text() == "changed by 4\n"
done = R.read_state(t / "bak"); assert set(done) == {"1", "2", "4"}, done
# next run: nothing pending (3 is blocked), prints nothing to run, no question, no new backup
rc, asked, ran = go(t, sd, root, home); assert rc == 0 and asked == [] and ran == [] and len(list((t / "bak").glob("owner-run-*"))) == 1
# one undo reverses all
assert R.undo(folders[0]) == 0
assert (root / "CLAUDE.md").read_text() == "orig\n" and not (root / "tools/runner/config.local.toml").exists()
assert R.undo(t) == 1

# a secret step answered n stays pending; the batch is still applied
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home, answers=("y", "n"))
assert rc == 0 and ("4_x.py", (), True) not in ran and set(R.read_state(t / "bak")) == {"1", "2"}
# failed check: stop, no question, nothing changed
t, sd, root, home = setup(fail_check="2"); rc, asked, ran = go(t, sd, root, home)
assert rc == 1 and asked == [] and all(f == ("--check",) for _, f, _ in ran) and (root / "CLAUDE.md").read_text() == "orig\n" and not (t / "bak").exists()
# answer n: nothing changed
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home, answers=("n",))
assert rc == 1 and len(asked) == 1 and (root / "CLAUDE.md").read_text() == "orig\n" and not (t / "bak").exists()
# --check: no question, no backup
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home, check=True)
assert rc == 0 and asked == [] and not (t / "bak").exists() and (root / "CLAUDE.md").read_text() == "orig\n"
# stop at first failure: 2 fails, secret 4 never runs, 1 is marked done, 2 is not
t, sd, root, home = setup(fail_apply="2"); rc, asked, ran = go(t, sd, root, home)
assert rc == 2 and ("4_x.py", (), True) not in ran and set(R.read_state(t / "bak")) == {"1"}
f = next((t / "bak").glob("owner-run-*")); assert json.loads((f / "manifest.json").read_text())["applied"] == ["1_x.py"]
R.undo(f); assert (root / "CLAUDE.md").read_text() == "orig\n"

# an unregistered script fails (here and in the real folder below)
t, sd, root, home = setup(); (sd / "9_new.py").write_text("print(1)\n")
assert any("9_new.py" in b and "not in the registry" in b for b in R.problems(R.load_registry(sd / "registry.json"), sd))
rc, asked, ran = go(t, sd, root, home); assert rc == 1 and asked == [] and ran == [] and not (t / "bak").exists()   # the runner itself refuses too
# registry rules
t, sd, root, home = setup(); reg = R.load_registry(sd / "registry.json")
bad = R.problems([dict(reg[0], kind="owner-only", reason="because")] + reg[1:], sd); assert any("KEEP reason" in b for b in bad), bad
bad = R.problems([dict(reg[0], secret=True)] + reg[1:], sd); assert any("secret script is owner-only" in b for b in bad), bad
bad = R.problems([dict(reg[0], status="maybe")] + reg[1:], sd); assert any("status" in b for b in bad), bad
bad = R.problems([dict(reg[0], file="nope.py")] + reg[1:], sd); assert any("does not exist" in b for b in bad), bad
assert R.problems(reg, sd) == []
# #3378: a done or retired script may have left the tree: its entry keeps id, file name, status and the last commit sha; pending/blocked/standing still need the file
gone = dict(reg[0], id="g1", file="gone.py", status="done", sha="0123456789abcdef0123456789abcdef01234567")
assert R.problems(reg + [gone], sd) == [], R.problems(reg + [gone], sd)
assert R.problems(reg + [dict(gone, status="retired")], sd) == []
assert any("does not exist" in b for b in R.problems(reg + [dict(gone, sha=None)], sd)), "no sha = the file must exist"
assert any("does not exist" in b for b in R.problems(reg + [dict(gone, sha="zz")], sd)), "a sha must be hex"
assert any("does not exist" in b for b in R.problems(reg + [dict(gone, status="pending", added="2026-01-01T00:00:00Z")], sd)), "a pending script needs its file"
# #875: a retired script is registered but never pending: not checked, not run, no 2 h alarm
rt = [dict(e, id="r1", file=e["file"], status="retired") for e in reg[:1]]
assert R.problems(rt + reg[1:], sd) == [] and not [e for e in R.effective(rt, set(), None) if e["status"] == "pending"]
assert R.stale_pending(rt, set(), R.epoch(rt[0]["added"]) + 10 ** 7) == [], "a retired script raises no alarm"
assert {e["id"]: e["status"] for e in R.load_registry()}["3303"] == "retired", "the script of #3303 is retired (#875)"

# the 2 h alarm: only pending (not blocked / done) older than 2 h; one call to the alarm; agent and owner-only both named
T0 = R.epoch("2026-12-06T00:00:00Z"); reg = R.load_registry(sd / "registry.json")
assert R.stale_pending(reg, {}, T0 + 3600) == []                                       # 1 h: quiet
st = R.stale_pending(reg, {}, T0 + 7300); assert [e["id"] for e in st] == ["1", "2", "4"], st   # 3 is blocked
assert [e["id"] for e in R.stale_pending(reg, {"1": "x"}, T0 + 7300)] == ["2", "4"]   # a done one is quiet
sent = []; alarm = lambda *a, **k: sent.append(a)
import time as _t; real = _t.time; _t.time = lambda: T0 + 7300
try: txt = R.alarm_tick(alarm, registry=sd / "registry.json", backup_root=t / "bak")
finally: _t.time = real
assert len(sent) == 1 and sent[0][0] == "OWNER-RUN-PENDING" and "script_gate.py" in txt and "owner-only: secret" in txt, (sent, txt)
assert R.alarm_tick(alarm, now=T0 + 60, registry=sd / "registry.json", backup_root=t / "bak") == "" and len(sent) == 1
# #3374: told once per change of state: the same pending set is not told again (the watchdog calls this every pass), a changed set is, and a cleared set re-arms it
def tick_at(now, reg=None):
    real = _t.time; _t.time = lambda: now
    try: return R.alarm_tick(alarm, registry=reg or sd / "registry.json", backup_root=t / "bak")
    finally: _t.time = real
assert tick_at(T0 + 7400) and len(sent) == 2                                                       # the quiet call above cleared the set: a new one is told again
for k in range(5): assert tick_at(T0 + 7400 + k * 600) == ""
assert len(sent) == 2, sent                                                                         # the same set: nothing more
rp2 = sd / "registry2.json"; reg2 = json.loads((sd / "registry.json").read_text(encoding="utf-8")); (reg2 if isinstance(reg2, list) else reg2["scripts"])[0]["status"] = "done"
rp2.write_text(json.dumps(reg2), encoding="utf-8")
tick_at(T0 + 9000, rp2); assert len(sent) == 3, sent                                              # the pending set changed: told once
tick_at(T0 + 9600, rp2); assert len(sent) == 3, sent

# REAL registry: valid, every script registered, the owner-only list of the owner (CLAUDE.md/settings edits + secrets)
reg = R.load_registry(); assert R.problems(reg) == [], R.problems(reg)
by = {e["id"]: e for e in reg}
for i in ("2425", "2055", "1732", "1858", "2422"): assert by[i]["kind"] == "owner-only" and by[i]["reason"] == "settings", i
for i in ("2240", "2415", "2091"): assert by[i]["secret"] and by[i]["kind"] == "owner-only" and by[i]["reason"] == "secret", i
for i in ("1837", "2067"): assert by[i]["kind"] == "owner-only" and by[i]["reason"] == "gate" and by[i]["gate_reason"], i   # #2648: the gate refused them
assert by["1890"]["kind"] == "pc-setting" and not by["1890"].get("gate_reason")      # #4119: our own Windows task is the PC-setting class now (tools/runner/test_pc_setting.py)
# #2648: a gate-refused script is owner-only (kept in the private home, NOT in the tracked registry) and the alarm text changes
t, sd, root, home = setup(); rp = sd / "registry.json"; raw = rp.read_text(encoding="utf-8")
reg = R.load_registry(rp); st = R.stale_pending(reg, {}, T0 + 7300)
before = R.alarm_text([e for e in st if e["id"] == "1"]); assert "agent-run" in before and "script_gate.py" in before
assert R.mark_gate_refused("1_x.py", "never: an irreversible delete", t / "bak") is True and R.mark_gate_refused("1_x.py", "again", t / "bak") is False
assert rp.read_text(encoding="utf-8") == raw                                  # the tracked registry is untouched
ref = R.read_refused(t / "bak")
st2 = R.stale_pending(reg, {}, T0 + 7300, refused=ref); e1 = [e for e in st2 if e["id"] == "1"]
assert e1 and e1[0]["kind"] == "owner-only" and e1[0]["reason"] == "gate"
after = R.alarm_text(e1); assert "agent-run" not in after and "script_gate.py" not in after and "irreversible delete" in after, after
sent2 = []; _t.time = lambda: T0 + 7300
try: txt = R.alarm_tick(lambda *a, **k: sent2.append(a), registry=rp, backup_root=t / "bak")
finally: _t.time = real
assert "1 (owner-only: gate - never: an irreversible delete)" in txt and "agent-run" not in txt, txt
# the registry check: an agent-kind script that the static gate rules refuse must be owner-only
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner")); import script_gate as G
for e in R.load_registry():
    if e.get("kind", "agent") == "agent" and (R.SCRIPTS / e["file"]).is_file(): assert G.eligible(R.SCRIPTS / e["file"]) == "", f"{e['id']}: agent kind but the gate refuses it: {G.eligible(R.SCRIPTS / e['file'])}"
# the TEMPLATE tells every new owner script to register itself (Acceptance line for owner-script issues)
tpl = (R.SCRIPTS / "TEMPLATE.py").read_text(encoding="utf-8")
assert "owner_scripts/registry/<id>.json" in tpl and "Acceptance line" in tpl and "owner_run.py" in tpl, "TEMPLATE.py must state the registry rule"
print("ok #2547 owner_run")

# #2799: a 'standing' script (use-only-when-you-want-to tool) is registered but never pending: not checked, not run, not asked, not alarmed
t, sd, root, home = setup(); reg = R.load_registry(sd / "registry.json")
(sd / "7_tool.py").write_text("print(1)\n")
reg7 = reg + [{"id": "7", "file": "7_tool.py", "status": "standing", "kind": "owner-only", "reason": "settings"}]
(sd / "registry.json").write_text(json.dumps({"scripts": reg7}))
assert R.problems(reg7, sd) == []
assert "7" not in [e["id"] for e in R.effective(reg7, {}) if e["status"] == "pending"]
assert "7" not in [e["id"] for e in R.stale_pending(reg7, {}, T0 + 10 * 86400)]
rc, asked, ran = go(t, sd, root, home)
assert all("7_tool.py" not in str(r) for r in ran) and all("7" not in a.split("apply ")[-1].split(" in this")[0].split(", ") for a in asked if "Step 2" in a), (asked, ran)

# #2996: delete / privacy / gate-refused / waits scripts are never in the batch yes: each its own y/N with the reason; n skips only that one
E5 = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "added": "2026-12-06T00:00:00Z"}, **k)
reg5 = [E5("1", kind="agent"), E5("2", reason="delete"), E5("3", reason="privacy"), E5("4", reason="gate", gate_reason="never: test reason"), E5("5", reason="settings", waits="a device first")]
def setup5():
    t, sd, root, home = setup(reg=reg5); shutil.copy(sd / "1_x.py", sd / "5_x.py"); return t, sd, root, home
t, sd, root, home = setup5(); rc, asked, ran = go(t, sd, root, home, answers=("y", "n", "n", "n", "n"))
assert rc == 0 and len(asked) == 5, asked
assert "apply 1 in" in asked[0], asked[0]
assert "Own step 2" in asked[1] and "Own step 3" in asked[2] and "never: test reason" in asked[3] and "a device first" in asked[4], asked
assert set(R.read_state(t / "bak")) == {"1"}, "an n on an own step must leave it pending and unapplied"
t, sd, root, home = setup5(); rc, asked, ran = go(t, sd, root, home, answers=("y", "y", "n", "n", "y"))
assert set(R.read_state(t / "bak")) == {"1", "2", "5"}
print("#2996 ok")

# #3021: a script can name the script it needs first ("needs": id). The runner runs them in that order, or leaves the dependent pending and says why.
E6 = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)
def setup6(reg):
    t, sd, root, home = setup(reg=reg)
    for f in sd.glob("*_x.py"):
        if f.name not in {e["file"] for e in reg}: f.unlink()      # only the fake scripts of this registry
    return t, sd, root, home
SEC = lambda i: E6(i, reason="secret", secret=True)
# the dependent (2, privacy, listed BEFORE its secret need 4) runs after it, never before
reg6 = [E6("2", reason="privacy", needs="4"), SEC("4")]
t, sd, root, home = setup6(reg6); rc, asked, ran = go(t, sd, root, home, answers=("y", "y"))
applied = [n for n, f, _ in ran if f == ()]; assert rc == 0 and applied == ["4_x.py", "2_x.py"], applied
assert "Secret step 4" in asked[0] and "Own step 2" in asked[1] and "needs 4" in asked[1], asked
# the need is skipped (n): the dependent is NOT asked, stays pending, and the reason is printed
import io, contextlib
t, sd, root, home = setup6(reg6); buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc, asked, ran = go(t, sd, root, home, answers=("n", "y"))
assert rc == 0 and len(asked) == 1 and not [1 for n, f, _ in ran if f == ()] and set(R.read_state(t / "bak")) == set(), (asked, ran)
assert "2" in buf.getvalue() and "needs 4" in buf.getvalue() and "still pending" in buf.getvalue(), buf.getvalue()
# the need already done earlier: the dependent runs on its own prompt
t, sd, root, home = setup6(reg6); R.mark_done(t / "bak", "4"); rc, asked, ran = go(t, sd, root, home, answers=("y",))
assert [n for n, f, _ in ran if f == ()] == ["2_x.py"] and len(asked) == 1 and "Own step 2" in asked[0], (asked, ran)
# the need fails: stop (exit 2), dependent never runs
t, sd, root, home = setup6(reg6); (sd / "4_x.py").write_text("import sys\nsys.exit(0 if '--check' in sys.argv else 1)\n")
rc, asked, ran = go(t, sd, root, home, answers=("y", "y")); assert rc == 2 and not [1 for n, f, _ in ran if n == "2_x.py" and f == ()]
# a non-secret dependent of a batch script is not in the batch yes; it is its own step after it
reg6 = [E6("1", kind="agent", reason=None), E6("2", kind="agent", reason=None, needs="1")]; [e.pop("reason") for e in reg6]
t, sd, root, home = setup6(reg6); rc, asked, ran = go(t, sd, root, home, answers=("y", "y"))
assert rc == 0 and "apply 1 in" in asked[0] and "Own step 2" in asked[1] and [n for n, f, _ in ran if f == ()] == ["1_x.py", "2_x.py"], (asked, ran)
# registry rules: needs must name another registered id, no cycles
t, sd, root, home = setup(); reg = R.load_registry(sd / "registry.json")
assert any("needs" in b and "9" in b for b in R.problems([dict(reg[0], needs="9")] + reg[1:], sd))
assert any("needs" in b for b in R.problems([dict(reg[0], needs="1")] + reg[1:], sd))
assert any("cycle" in b for b in R.problems([dict(reg[0], needs="2"), dict(reg[1], needs="1")] + reg[2:], sd))
assert R.problems([dict(reg[1], needs="1")] + [reg[0]] + reg[2:], sd) == []
# the real registry: 2807 needs the key made by 2091 (a secret step), and the file ends with a newline
by = {e["id"]: e for e in R.load_registry()}
assert by["2807"].get("needs") == "2091" and by["2091"].get("secret"), by["2807"]
assert all(f.read_text(encoding="utf-8").endswith("}\n") for f in R.REGISTRY.glob("*.json")), "every registry entry file must end with a newline"
print("#3021 ok")

# ---- #3972: --only = one script (plus the pending one it needs); --cmd = the owner's one command, copied ----
import contextlib, io, subprocess
E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)
reg = [E("1"), E("2", needs="1"), E("3", kind="agent"), E("4", status="done")]
def only(sid):
    t, sd, root, home = setup(reg=reg); ran = []
    def run(p, flags, cwd, env=None, interactive=False): ran.append((p.name, tuple(flags))); return R.run_script(p, flags, cwd, env)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.main(root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: "y", run=run, only=sid)
    return rc, [n for n, f in ran if not f], out.getvalue(), R.read_state(t / "bak")
rc, ran, out, done = only("1"); assert rc == 0 and ran == ["1_x.py"] and set(done) == {"1"}, (ran, out)
rc, ran, out, done = only("2"); assert rc == 0 and ran == ["1_x.py", "2_x.py"] and set(done) == {"1", "2"}, (ran, out)   # the need comes first
rc, ran, out, done = only("4"); assert rc == 0 and ran == [] and "done" in out, out
rc, ran, out, done = only("nope"); assert rc == 1 and ran == [] and "Nothing changed" in out, out

t, sd, root, home = setup(reg=reg); cfg = {"owner_python": "P:/py.exe", "main_checkout": "M:/repo"}; got = []
def give(sid, clip_ok=True):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.give(sid, registry=sd / "registry.json", backup_root=t / "bak", cfg=cfg, clip=lambda s: got.append(s) or clip_ok)
    return rc, out.getvalue()
rc, out = give("1"); assert rc == 0 and got == ["P:/py.exe M:/repo/tools/owner_run.py --only 1 --yes"] and got[0] in out and "Copied" in out, (got, out)
rc, out = give("1_x.py"); assert rc == 0 and got[-1].endswith("--only 1 --yes"), got
rc, out = give("1", clip_ok=False); assert rc == 0 and "Not copied" in out and got[-1] in out, out
n = len(got)
rc, out = give("3"); assert rc == 1 and "script_gate.py" in out and len(got) == n, out            # agent-kind: not the owner's, nothing copied
assert give("4")[0] == 1 and give("nope")[0] == 1 and len(got) == n
R.mark_gate_refused("3_x.py", "approver DENY: x", t / "bak"); rc, out = give("3"); assert rc == 0 and got[-1].endswith("--only 3"), out   # refused by the gate = his, and it keeps its own question (#5968)
# a script that is not pending or not registered: the script itself
assert R.one_command("4_x.py", registry=sd / "registry.json", cfg=cfg) == "P:/py.exe M:/repo/tools/owner_scripts/4_x.py"
assert R.one_command("new.py", registry=sd / "registry.json", cfg=cfg) == "P:/py.exe M:/repo/tools/owner_scripts/new.py"
assert subprocess.run([sys.executable, str(Path(R.__file__)), "--cmd"], capture_output=True).returncode == 2
print("#3972 ok")

# ---- #5968: --yes never answers for a money / privacy / gate-refused / waits (or secret / delete) script: its own question is still asked ----
E8 = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)
KINDS = {"money": dict(reason="money"), "force-push": dict(reason="force-push"), "privacy": dict(reason="privacy"), "delete": dict(reason="delete"), "gate": dict(reason="gate", gate_reason="never: test reason"),
         "waits": dict(waits="a device first"), "secret": dict(reason="secret", secret=True), "gate at run time": dict(kind="agent", reason=None)}
def one(reg, sid, yes=False, answer="n", refuse=None):
    """One --only run on a fake registry -> (exit code, questions asked, scripts applied, printed text, the ready command)."""
    t, sd, root, home = setup6(reg); asked = []; ran = []
    if refuse: R.mark_gate_refused(refuse, "approver DENY: x", t / "bak")
    def run(p, flags, cwd, env=None, interactive=False): ran.append((p.name, tuple(flags))); return R.run_script(p, flags, cwd, env)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.main(root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: asked.append(q) or answer, run=run, only=sid, yes=yes, cfg=cfg)
    return rc, asked, [n for n, f in ran if not f], out.getvalue(), R.one_command(sid, registry=sd / "registry.json", cfg=cfg)
for kind, extra in KINDS.items():
    ref = "1_x.py" if kind == "gate at run time" else None
    for reg8, sid in (([E8("1", **extra)], "1"), ([E8("1", **extra), E8("2", needs="1")], "2")):      # the script itself, and a plain one that needs it
        rc, asked, ran, out, cmd = one(reg8, sid, yes=True, refuse=ref)
        assert rc == 1 and ran == [] and "terminal" in out and "--yes" not in cmd and f"owner_run.py --only {sid}\n" in out, (kind, sid, rc, ran, out, cmd)
        rc, asked, ran, out, cmd = one(reg8, sid, refuse=ref)
        assert len(asked) == 1 and "1" in asked[0] and "[y/N]" in asked[0] and ran == [], (kind, sid, asked, ran)      # asked; n = not run
        rc, asked, ran, out, cmd = one(reg8, sid, answer="y", refuse=ref)
        assert rc == 0 and len(asked) == len(reg8) and "1_x.py" in ran, (kind, sid, asked, ran, out)
# a plain settings script still takes --yes, with no question to the owner
rc, asked, ran, out, cmd = one([E8("1")], "1", yes=True); assert rc == 0 and asked == [] and ran == ["1_x.py"] and cmd.endswith("--only 1 --yes"), (rc, asked, ran, out, cmd)
# the gate's to-do card is written BEFORE the refusal is recorded (script_gate.py): the command of an agent-kind script has no --yes even then
t, sd, root, home = setup6([E8("1", kind="agent", reason=None), E8("2", kind="pc-setting")])
assert not any("--yes" in R.one_command(i, registry=sd / "registry.json", cfg=cfg) for i in "12")
print("#5968 ok")

# ---- #6055: force-push and money scripts always keep their own question; a refused script is the owner's own in every place that reads the registry ----
# a full run: money and force-push are not in the batch y/N; each is its own y/N that says why, and n skips only that one
reg9 = [E8("1"), E8("2", reason="money"), E8("3", reason="force-push")]
t, sd, root, home = setup6(reg9); rc, asked, ran = go(t, sd, root, home, answers=("y", "n", "y"))
assert rc == 0 and len(asked) == 3 and "apply 1 in" in asked[0], asked
assert "Own step 2" in asked[1] and "money" in asked[1] and "Own step 3" in asked[2] and "force push" in asked[2], asked
assert [n for n, f, _ in ran if f == ()] == ["1_x.py", "3_x.py"] and set(R.read_state(t / "bak")) == {"1", "3"}, ran
# the docstring says the same: both are named in the "own y/N step" list and in the "no --yes" list
own_text = next(l for l in R.__doc__.splitlines() if "ONE y/n for the routine" in l) + next(l for l in R.__doc__.splitlines() if "each their own y/N step" in l)
yes_text = next(l for l in R.__doc__.splitlines() if "the ready command adds --yes" in l)
for w in ("money", "force-push", "privacy", "delete", "gate-refused"): assert w in own_text and w in yes_text, w
# once the refusal is recorded the command is built from the owner's entry, not from the registry's "agent" (before it: still agent)
t, sd, root, home = setup6([E8("1", kind="agent", reason=None)]); rp = sd / "registry.json"; seen = []; real_flag = R.yes_flag
R.yes_flag = lambda es: seen.append([(e["kind"], e.get("reason")) for e in es]) or real_flag(es)
try:
    before = R.one_command("1", registry=rp, cfg=cfg, backup_root=t / "bak"); R.mark_gate_refused("1_x.py", "never: a force push", t / "bak")
    after = R.one_command("1", registry=rp, cfg=cfg, backup_root=t / "bak")
finally: R.yes_flag = real_flag
assert seen == [[("agent", None)], [("owner-only", "gate")]], seen
assert before == after == "P:/py.exe M:/repo/tools/owner_run.py --only 1", (before, after)      # never --yes, before or after
buf = io.StringIO()
with contextlib.redirect_stdout(buf): go(t, sd, root, home, check=True)
assert "owner-only" in buf.getvalue() and "agent" not in buf.getvalue(), buf.getvalue()
print("#6055 ok")
