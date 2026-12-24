"""#5605: tools/setup/server_backup.py writes the backup settings with this server's paths (temp folders).
Run: python3 tools/test_server_backup.py"""
import contextlib, io, os, sys, tempfile, tomllib
from pathlib import Path

top = Path(tempfile.mkdtemp(prefix="sb-"))
private, main, reports, claude = top / "private-home", top / "factory" / "a", top / "factory" / "reports", top / "claude"
os.environ.update(OREN_TEST="1", OREN_HOME=str(private), PRIVATE_NAMES="Zzname")
TOOLS = Path(__file__).resolve().parent
for d in ("setup", "backup", "runner"): sys.path.insert(0, str(TOOLS / d))
import server_backup as B, backup

private.mkdir(); (main / "tools" / "runner").mkdir(parents=True)
handoff = top / "factory" / "INSPECTOR_HANDOFF.md"
cfg = {"main_checkout": str(main), "inspector_handoff": str(handoff), "reports_dir": str(reports)}
local = main / "tools" / "runner" / "config.local.toml"
target = private / "backup.toml"

def go(*args, code=0):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = B.main(list(args), cfg=cfg, claude=claude)
    assert rc == code, (rc, code, out.getvalue())
    return out.getvalue()

def snap(): return {str(p): (p.read_bytes() if p.is_file() else None) for p in top.rglob("*")}

# no settings of this machine yet: setup.sh comes first, nothing is written
assert "setup.sh" in go(code=1) and not target.exists()
local.write_text('this_machine = "server"\n', encoding="utf-8")

# dry run: changes nothing
before = snap(); out = go("--check", code=1); assert snap() == before and "WOULD" in out, out

# the public key and the handoff are not there yet: written without the handoff, both said
out = go(code=1)
assert "backup.pub" in out and "INSPECTOR_HANDOFF" in out, out
pack = tomllib.loads(target.read_text(encoding="utf-8"))["pack"]
assert pack == {"runs": (main / "tools/runner/.runs").as_posix(), "private": private.as_posix(), "config": local.as_posix(),
                "reports": reports.as_posix(), "claude": claude.as_posix()}, pack

# every listed place exists, so tools/backup/backup.py takes the list
list(backup.walk(backup.settings()[1], ["Zzname"]))

# the rest arrives: the file this script wrote is backed up first, then rewritten; a second run changes nothing
(private / "backup.pub").write_text("key", encoding="utf-8"); handoff.write_text("h", encoding="utf-8")
old = target.read_bytes(); out = go()
kept = list((private / "owner_backups").glob("5605-*backup.toml"))
assert len(kept) == 1 and kept[0].read_bytes() == old and str(kept[0]) in out, out
assert tomllib.loads(target.read_text(encoding="utf-8"))["pack"]["handoff"] == handoff.as_posix()
before = snap(); assert "nothing to change" in go() and snap() == before

# a file somebody else wrote is left alone
target.write_text('[pack]\nmine = "/x"\n', encoding="utf-8"); before = snap()
assert "Nothing changed" in go(code=1) and snap() == before

go("--chek", code=2)
print("ok")
