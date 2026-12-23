"""#4788/#4802: the owner script changes only the CLAUDE.md KEEP line: --check changes nothing, backup first, unexpected text = nothing changed,
already done = untouched, unknown flag = exit 2, and it applies to the REAL CLAUDE.md text. Run: python3 tools/test_owner_script_4788.py"""
import importlib.util, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "4788_keep_line.py"
spec = importlib.util.spec_from_file_location("owner4788", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def repo(text):
    r = Path(tempfile.mkdtemp(prefix="r4788-")); (r / "CLAUDE.md").write_bytes(text.encode("utf-8")); return r
real = (REPO / "CLAUDE.md").read_bytes().decode("utf-8")
KEEP = "- Only these reach the owner (KEEP): money or paid limits, secrets/keys/logins, the kid's privacy, irreversible deletes, clicks only his account can make, and the merge OK of a merge-system PR after its Opus review (#3295). Everything else the agents decide.\n"
text = "# rules\n" + KEEP + "- second bullet\r\nlast line\n"
# a. --check: nothing changes, no backup
r, b = repo(text), Path(tempfile.mkdtemp(prefix="b4788-"))
assert m.main(check=True, root=r, backups=b) == 0 and (r / "CLAUDE.md").read_bytes() == text.encode() and not list(b.iterdir()), "--check changes nothing"
# b. real run: only the KEEP line changes, backup holds the old bytes
assert m.main(root=r, backups=b) == 0
got = (r / "CLAUDE.md").read_bytes().decode("utf-8")
want = text.replace(m.OLD, m.NEW)
assert got == want and "merge OK of a merge-system PR" not in got and "irreversible deletes, and clicks only his account can make (merge-system PRs: the Opus approver decides, owner 19 Dec, #4788). Everything" in got
assert got.split("\n", 2)[2] == text.split("\n", 2)[2], "every other line is unchanged (also the CRLF one)"
baks = list(b.glob("CLAUDE.md.4788.*")); assert len(baks) == 1 and baks[0].read_bytes() == text.encode(), "backup first, old content"
# c. already done: untouched
snap = (r / "CLAUDE.md").read_bytes()
assert m.main(root=r, backups=b) == 0 and (r / "CLAUDE.md").read_bytes() == snap and len(list(b.iterdir())) == 1
# d. unexpected text (missing or twice): nothing changed, no backup
for bad in ("# nothing here\n", text + KEEP):
    r2, b2 = repo(bad), Path(tempfile.mkdtemp(prefix="b4788-"))
    assert m.main(root=r2, backups=b2) == 1 and (r2 / "CLAUDE.md").read_bytes() == bad.encode() and not list(b2.iterdir())
# e. no CLAUDE.md in the root
assert m.main(root=Path(tempfile.mkdtemp(prefix="e4788-"))) == 1
# f. unknown flag: exit 2 before any change
p = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert p.returncode == 2, p.returncode
# g. the REAL CLAUDE.md of this checkout: either the old text exactly once (applies) or already done; never anything else
r3, b3 = repo(real), Path(tempfile.mkdtemp(prefix="b4788-"))
assert real.count(m.OLD) == 1 or (m.NEW in real and m.OLD not in real), "real CLAUDE.md: old text once, or already done"
assert m.main(root=r3, backups=b3) == 0
after = (r3 / "CLAUDE.md").read_bytes().decode("utf-8")
assert m.NEW in after and len(after) <= 10500, "CLAUDE.md stays within its 10500 cap (tools/runner/startup.py SHARED)"
print("ok #4788 owner script")
