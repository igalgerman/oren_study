"""#6803: the exported GAME tree (tools/split/export.py) can deploy to production. The whole production path of deploy.sh runs in it with
fake network commands, up to the upload (oren2/ci/deploy_path.py). Also: in THIS repo a missing console folder still stops the deploy.
Run: python3 tools/test_game_deploy_path.py"""
import os, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "split"))
import common as C

if not C.name_check_available() or os.name == "nt":
    print("SKIP test_game_deploy_path: no game tree (#797) or not on Linux"); sys.exit(0)
sys.path.insert(0, str(ROOT / "oren2" / "ci"))   # game-tree-ok: skipped above without the game tree
import deploy_path as P

tmp = Path(tempfile.mkdtemp(prefix="game-deploy-"))
game = tmp / "game"; C.build_tree(ROOT, game)
assert not (game / "tools" / "console").exists(), "the game tree now holds the console: this test must be rewritten"

ok, line, info = P.walk(game)
assert ok, line + "\n" + info["log"][-2000:]

# no table of the game's database is created, changed or removed by the change: only the game's own migrations and the one read
mig = [m.read_text(encoding="utf-8") for m in sorted((game / "oren2" / "cf" / "migrations").glob("*.sql"))]
assert mig and info["sql"][:-1] == mig, "the game-only deploy sends other SQL than the game's own migrations"
assert info["sql"][-1].startswith("SELECT count(*)"), info["sql"][-1]

# the same tree WITHOUT the explicit marker behaves like this repo with its console folder gone: stop, nothing sent
bare = tmp / "bare"; shutil.copytree(game, bare); (bare / "oren2" / "cf" / "game-only").unlink()
ok, line, info = P.walk(bare)
assert not ok and "console folder missing" in line and not info["sql"], line

# this repo: no marker, so a missing console folder stops the deploy; with the folder the path runs
assert not (ROOT / "oren2" / "cf" / "game-only").exists(), "the game-only marker must never exist in this repo"   # game-tree-ok
ok, line, info = P.walk(ROOT)
assert ok, line + "\n" + info["log"][-2000:]
assert len(info["sql"]) > len(mig) + 1, "this repo's deploy applies the console migrations too"
gone = tmp / "infra-gone"; shutil.copytree(ROOT / "oren2", gone / "oren2", ignore=shutil.ignore_patterns("node_modules", ".tmp", "dist"))   # game-tree-ok
ok, line, info = P.walk(gone)
assert not ok and "console folder missing" in line, line

shutil.rmtree(tmp, ignore_errors=True)
print("PASS test_game_deploy_path")
