"""#4140: every tools/owner_run.py run ends with a verdict block as the LAST lines: one overall line (ALL PASSED / FAILED / NOTHING RAN), then PASSED / FAILED / NOT RUN
with counts and ids; each FAILED id has its reason and the one command to run next; a stop says how many scripts were not reached; the same block tops the saved owner-summary file.
Cases: all passed, one failed with others not reached, only held scripts (plain, --only and --ready). Run: python3 tools/test_owner_run_verdict.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R
import contextlib, io, json, tempfile
CFG = {"owner_python": "P:/py.exe", "main_checkout": "M:/repo"}
def fake(n, check_rc=0, check_out="", apply_rc=0, apply_out=""):
    return (f"import sys\nif '--check' in sys.argv:\n    print({check_out!r}); sys.exit({check_rc})\n"
            f"print({apply_out!r})\nsys.exit({apply_rc})\n")
def setup(scripts, reg):
    t = Path(tempfile.mkdtemp(prefix="t4140-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; (root / "tools/runner").mkdir(parents=True); home = t / "home"; home.mkdir()
    (root / "CLAUDE.md").write_text("orig\n", encoding="utf-8")
    for i, src in scripts.items(): (sd / f"{i}_x.py").write_text(src, encoding="utf-8")
    (sd / "registry.json").write_text(json.dumps({"scripts": reg}), encoding="utf-8")
    return t, sd, root, home
E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "agent", "added": "2026-12-06T00:00:00Z"}, **k)
OWN = lambda i, **k: E(i, kind="owner-only", reason="settings", **k)
def go(t, sd, root, home, answers=(), check=False, only=None, ready=True):
    ans = list(answers); ask = lambda q: ans.pop(0) if ans else "n"; ran = []
    def run(p, flags, cwd, env=None, interactive=False):
        ran.append((p.name, tuple(flags))); return R.run_script(p, flags, cwd, env)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        if ready: rc = R.ready(check=check, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=ask, run=run, cfg=CFG)
        else: rc = R.main(check=check, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=ask, run=run, only=only)
    return rc, [], ran, out.getvalue()


def last(out, n): return out.rstrip("\n").splitlines()[-n:]

# unit: the block itself
b = R.verdict_block(["1", "2"], [], [])
assert b.splitlines()[0] == "ALL PASSED", b
assert "PASSED (2): 1, 2" in b and "FAILED (0): none" in b and "NOT RUN (0): none" in b, b
b = R.verdict_block([], [], [("7", "held")])
assert b.splitlines()[0] == "NOTHING RAN", b
b = R.verdict_block(["1"], [("2", "exit 1: boom", "run X")], [("3", "not reached"), ("4", "not reached")])
assert b.splitlines()[0] == "FAILED - stopped at 2, 2 scripts not reached", b
assert "  2: exit 1: boom" in b and "next: run X" in b, b
# colour only when asked; words always
c = R.verdict_block(["1"], [("2", "x", "y")], [], colour=True)
assert "\033[" in c and "FAILED" in c and "\033[" not in R.verdict_block(["1"], [("2", "x", "y")], []), c

# ---- plain run, all passed ----
reg = [E("1"), E("2")]
t, sd, root, home = setup({"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y",), ready=False)
assert rc == 0, (rc, out)
tail = "\n".join(last(out, 4)); assert "ALL PASSED" in last(out, 4)[0] and "PASSED (2): 1, 2" in tail and "FAILED (0): none" in tail and "NOT RUN (0): none" in tail, out

# ---- plain run, one failed with others not reached ----
reg = [E("1"), E("2"), E("3"), E("4")]
t, sd, root, home = setup({"1": fake("1"), "2": fake("2", apply_rc=1, apply_out="boom"), "3": fake("3"), "4": fake("4")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y",), ready=False)
assert rc == 2, (rc, out)
L = last(out, 6); assert L[0].startswith("FAILED - stopped at 2, 2 scripts not reached"), L
tail = "\n".join(L); assert "PASSED (1): 1" in tail and "FAILED (1): 2" in tail and "NOT RUN (2): 3, 4" in tail, tail
assert "owner_run.py --only 2" in tail and "boom" in tail, tail          # reason + the one command

# ---- #4145: N counts only the scripts never reached; held ones stay under NOT RUN but are not counted ----
b = R.verdict_block(["1"], [("2", "exit 1: boom", "run X")], [("3", "held"), ("4", "not reached"), ("5", "you answered no"), ("6", "already done"), ("7", "needs 2")])
assert b.splitlines()[0] == "FAILED - stopped at 2, 1 script not reached", b
assert "NOT RUN (5): 3, 4, 5, 6, 7" in b, b
reg = [OWN("1", status="blocked", note="held until X"), E("2"), E("3"), E("4")]
t, sd, root, home = setup({"1": fake("1"), "2": fake("2", apply_rc=1, apply_out="boom"), "3": fake("3"), "4": fake("4")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y",), ready=False)
assert rc == 2 and last(out, 6)[0].startswith("FAILED - stopped at 2, 2 scripts not reached"), out
# ---- #4145: --ready names the script whose apply failed, not an earlier failed check ----
reg = [OWN("1"), OWN("2"), OWN("3")]
t, sd, root, home = setup({"1": fake("1", check_rc=1, check_out="No token."), "2": fake("2", check_out="CHECK: b", apply_rc=1, apply_out="bad"), "3": fake("3", check_out="CHECK: c")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y", "y"))
assert rc == 2, (rc, out)
L = last(out, 8); assert L[0] == "FAILED - stopped at 2, 1 script not reached", L
tail = "\n".join(L); assert "FAILED (2): 1, 2" in tail and "  1: check failed" in tail and "  2: exit 1" in tail and "next:" in tail, tail
saved = sorted((t / "bak").glob("owner-summary-*.txt"))[-1].read_text(encoding="utf-8")
assert saved.startswith(L[0]), saved[:200]

# ---- plain run, a failed check ----
reg = [E("1"), E("2")]
t, sd, root, home = setup({"1": fake("1"), "2": fake("2", check_rc=1, check_out="No token.")}, reg)
rc, asked, ran, out = go(t, sd, root, home, ready=False)
assert rc == 1 and "FAILED" in last(out, 6)[0] and "No token" in out.split("FAILED", 1)[-1], out
assert last(out, 6)[0] == "FAILED - 1 script failed" and "stopped at" not in out.split("Step 1")[-1] and "not reached" not in out.split("Step 1")[-1], out    # #4145
reg = [E("1"), E("2")]
t, sd, root, home = setup({"1": fake("1"), "2": fake("2", check_rc=1, check_out="No token.")}, reg)
rc, asked, ran, out = go(t, sd, root, home, only="2", ready=False)
assert last(out, 6)[0] == "FAILED - 1 script failed" and "not reached" not in out.split("Step 1")[-1], out

# ---- only held scripts, plain / --only / --ready ----
reg = [OWN("1", status="blocked", note="held until X")]
t, sd, root, home = setup({"1": fake("1")}, reg)
for kw in ({"ready": False}, {"ready": False, "only": "1"}, {"ready": True}):
    rc, asked, ran, out = go(t, sd, root, home, **kw)
    assert ran == [] and last(out, 4)[0] == "NOTHING RAN" and "NOT RUN (1): 1" in out.split("NOTHING RAN")[-1], (kw, out)

# ---- --ready: block last, same block on top of the saved file ----
reg = [OWN("1"), OWN("2", apply=True) if False else OWN("2"), OWN("3")]
t, sd, root, home = setup({"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b", apply_rc=1, apply_out="bad"), "3": fake("3", check_out="CHECK: c")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y", "y"))
assert rc == 2, (rc, out)
L = last(out, 6); assert L[0].startswith("FAILED - stopped at 2, 1 scripts not reached") or L[0].startswith("FAILED - stopped at 2, 1 script not reached"), L
saved = sorted((t / "bak").glob("owner-summary-*.txt"))[-1].read_text(encoding="utf-8")
assert saved.startswith(L[0]), saved[:200]
assert "PASSED (1): 1" in saved and "FAILED (1): 2" in saved and "NOT RUN (1): 3" in saved
reg = [OWN("1"), OWN("2")]
t, sd, root, home = setup({"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b")}, reg)
rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y")); assert rc == 0 and last(out, 4)[0] == "ALL PASSED", out
print("ok owner_run verdict block")
