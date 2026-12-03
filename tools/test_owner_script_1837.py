"""#1837: the owner script moves the owner's config.toml edits to config.local.toml: backup first, changes nothing when unexpected,
verifies the merge, --check changes nothing; and the runner then reads the local value (end to end, temp repo).
Run: python3 tools/test_owner_script_1837.py"""
import importlib.util, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1837", HERE / "owner_scripts" / "1837_config_local.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
sys.path.insert(0, str(HERE / "runner")); import localcfg

BASE = '# c\nmodel = "sonnet"\nremote_lanes = 6\n[credit_review]\nenabled = false   # owner switch\nautoreload_off_confirmed = false\nmax_turns = 60\n'
def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
def repo(work_text):
    t = Path(tempfile.mkdtemp(prefix="t1837-")); (t / "tools" / "runner").mkdir(parents=True)
    g(t, "init", "-q", "-b", "main"); g(t, "config", "user.email", "t@example.invalid"); g(t, "config", "user.name", "t")
    (t / S.CFG).write_text(BASE, encoding="utf-8"); g(t, "add", "."); g(t, "commit", "-q", "-m", "i")
    (t / S.CFG).write_text(work_text, encoding="utf-8"); return t
EDIT = BASE.replace("enabled = false", "enabled = true").replace("autoreload_off_confirmed = false", "autoreload_off_confirmed = true")

# --check changes nothing and names the values
t = repo(EDIT); bk = Path(tempfile.mkdtemp(prefix="bk1837-")) / "b"
assert S.main(check=True, root=t, backup_dir=bk) == 0 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and not (t / S.LOCAL).exists() and not bk.exists()
# real run: backup, local file, clean config.toml, same merged config
assert S.main(root=t, backup_dir=bk) == 0
assert (bk / "config.toml").read_text(encoding="utf-8") == EDIT, "backup has the owner's edited file"
assert g(t, "status", "--porcelain").strip() == "?? tools/runner/config.local.toml", g(t, "status", "--porcelain")
assert tomllib.loads((t / S.CFG).read_text(encoding="utf-8")) == tomllib.loads(BASE)
assert localcfg.load(t / "tools" / "runner") == tomllib.loads(EDIT), "the runner's view equals the owner's old config"
assert S.main(root=t, backup_dir=bk.parent / "bk2") == 0 and not (bk.parent / "bk2").exists(), "second run: already done, no backup"
# unexpected: a new key, a new table, an existing local file -> nothing changed
for bad in (EDIT + "new_key = 1\n", BASE.replace('remote_lanes = 6\n', "")):
    t = repo(bad); assert S.main(root=t, backup_dir=bk.parent / "x") == 1 and (t / S.CFG).read_text(encoding="utf-8") == bad and not (t / S.LOCAL).exists() and not (bk.parent / "x").exists(), bad
t = repo(EDIT); (t / S.LOCAL).write_text("a = 1\n", encoding="utf-8")
assert S.main(root=t, backup_dir=bk.parent / "x") == 1 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and (t / S.LOCAL).read_text(encoding="utf-8") == "a = 1\n"
# a top-level value and a string with quotes survive the round trip
t = repo(BASE.replace('model = "sonnet"', 'model = "opus \\"x\\""').replace("remote_lanes = 6", "remote_lanes = 3"))
assert S.main(root=t, backup_dir=bk.parent / "x") == 0 and localcfg.load(t / "tools" / "runner")["model"] == 'opus "x"' and localcfg.load(t / "tools" / "runner")["remote_lanes"] == 3
print("test_owner_script_1837: ok")
