"""#6177 the owner's switch script: only root changes a step, a step without its hard stops is refused with what is missing, --check changes nothing, --undo puts it back."""
import contextlib, importlib, io, os, stat, subprocess, sys, tempfile, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "owner_scripts"))
O = importlib.import_module("6177_role_switch"); S = O.S
f = Path(tempfile.mkdtemp()) / "factory-routing.toml"
O.localcfg.owner_only = lambda st: stat.S_ISREG(st.st_mode)      # CI is not root; who may own the file: tools/runner/test_role_switch.py
asked = []
def go(*argv, ask=lambda a: asked.append(a) or (0, ""), euid=0):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): rc = O.main(list(argv), ask=ask, euid=euid, path=f)
    return rc, out.getvalue()
rows = lambda: tomllib.loads(f.read_text(encoding="utf-8"))["role_routing"]
no = lambda a: (1, "the hard stop for a merge did not hold in a Codex session")

rc, out = go(); assert rc == 0 and all(r in out for r in S.ROLES) and not f.exists(), out
rc, out = go("inspector=codex", euid=1000); assert rc == 1 and "Only the owner" in out and not f.exists(), "an agent's user is refused"
for bad in (["--bogus"], ["inspector"], ["nobody=codex"], ["inspector=co dex"], ["inspector=codex", "inspector=claude"], ["--undo", "inspector=claude"], ["--check", "--undo"]):
    rc, out = go(*bad); assert rc == 2 and not f.exists() and not asked, (bad, out)
rc, out = go("inspector=codex", "--check"); assert rc == 0 and "inspector: claude -> codex" in out and not f.exists() and asked == [["missing", "inspector", "codex"]], out
rc, out = go("inspector=codex", ask=no); assert rc == 1 and "REFUSED inspector=codex" in out and "a merge did not hold" in out and not f.exists(), out
rc, out = go("inspector=codex", "inbox=claude:opus", ask=lambda a: no(a) if a[1] == "inbox" else (0, "")); assert rc == 1 and not f.exists(), "one refusal: nothing changes"

rc, out = go("inspector=codex:sol:high"); assert rc == 0 and rows() == {**{r: "claude" for r in S.ROLES}, "inspector": "codex:sol:high"} | {k: v for k, v in rows().items() if v == "router"}, out
if os.name != "nt": assert stat.S_IMODE(f.stat().st_mode) == 0o644, "nobody but its owner writes it"
rc, out = go("inspector=codex:sol:high"); assert rc == 0 and "Already so" in out
asked.clear(); rc, out = go("inspector=claude", ask=no); assert rc == 0 and rows()["inspector"] == "claude", "back to Claude needs no check"
rc, out = go("--undo"); assert rc == 0 and rows()["inspector"] == "codex:sol:high", out
rc, out = go("--undo"); assert rc == 0 and "no earlier change" in out and rows()["inspector"] == "codex:sol:high", out
f.unlink(); go("worker=codex"); rc, out = go("--undo"); assert rc == 0 and not f.exists(), "the first change undone: no file, as before it"

p = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "6177_role_switch.py"), "--bogus"], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 2, p
print("test_owner_script_6177: OK")
