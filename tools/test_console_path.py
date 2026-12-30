"""#1379 the owner console lives in INFRA (tools/console/), not in the game folder.
Fails with the list of what is still in the game folder. Run: python3 tools/test_console_path.py"""
import shutil
import os, re, sqlite3, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
CON = ROOT / "tools" / "console"
GAME = ROOT / "oren2"  # game-tree-ok: only asserts the console is NOT in the game folder (a missing folder passes)

# 1. the console source (page, api, github hook, its migrations) is under tools/console/
PARTS = ["console_part.js", "console_page.html", "ghhook_part.js"]
MIGR = ["0002_console.sql", "0003_console_auth.sql", "0004_todos.sql", "0005_console_msgs.sql",
        "0006_pending_answers.sql", "0006_topics_view.sql", "0007_gh_events.sql", "0008_console_state.sql", "0009_console_cmds.sql", "0010_merge_cards.sql", "0010_journal_adds.sql", "0011_merge_card_link.sql", "0013_question_why.sql", "0014_console_login.sql", "0015_questions_index.sql", "0025_event_packs.sql"]
missing = [p for p in PARTS if not (CON / p).is_file()] + [f"migrations/{m}" for m in MIGR if not (CON / "migrations" / m).is_file()]
assert not missing, "missing from tools/console/: " + ", ".join(missing)

# 2. nothing of the console is left in the game folder
left = [str(p.relative_to(ROOT)) for p in sorted(GAME.rglob("*"))
        if p.is_file() and "node_modules" not in p.parts and "dist" not in p.parts
        and (re.search(r"(console_part|console_page|ghhook_part)", p.name) or (p.parent == GAME / "cf" / "migrations" and p.name in MIGR))]
assert not left, "console files still in the game folder: " + ", ".join(left)

# 3. the game keeps only its own first migration; the data (tables and columns) is the same as before the move
TABLES = {"questions", "notices", "con_clients", "con_txn", "con_tokens", "con_otc", "con_mail", "todos", "console_msgs",
          "console_projects", "pending_answers", "topics_view", "gh_events", "console_state", "console_cmds", "merge_cards", "merge_card_links", "journal_adds", "question_why", "con_sessions", "con_login"}
db = sqlite3.connect(":memory:")
for d in ((GAME / "cf" / "migrations",) if GAME.is_dir() else ()) + (CON / "migrations",):  # game-tree-ok
    for m in sorted(d.glob("*.sql")):
        db.executescript(m.read_text(encoding="utf-8")); db.executescript(m.read_text(encoding="utf-8"))   # idempotent (#869)
have = {r[0] for r in db.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")}
assert TABLES <= have, "console tables not created by the migrations: " + ", ".join(sorted(TABLES - have))
if GAME.is_dir():  # game-tree-ok
    assert {"saves", "evlog", "tts_audio", "diag", "meta"} <= have, "the game tables are gone: " + ", ".join(sorted(have))
    assert not any(m.name in MIGR for m in (GAME / "cf" / "migrations").glob("*.sql")), "a console migration is still in the game folder"

if GAME.is_dir():  # game-tree-ok
    # 4. the game build finds the console in INFRA: the worker holds the console api, page and github hook
    # (built into a temp file, WORKER_OUT: never over cf/dist/_worker.js, which a test run in the same checkout may be reading)
    tmp = Path(tempfile.mkdtemp(prefix="console-path-"))
    def build(out, **env):
        r = subprocess.run([sys.executable, "cf/tools/make_worker.py"], cwd=GAME, capture_output=True, text=True, env={**os.environ, "WORKER_OUT": str(out), **env})
        assert r.returncode == 0, r.stdout + r.stderr
        return out.read_text(encoding="utf-8")
    w = build(tmp / "with.js")
    for needle in ("function consoleApi", "function ghHookApi", "const CON_PAGE=", "async function consoleMcp"):
        assert needle in w, "the built worker lacks " + needle
    assert w.count("function consoleApi") == 1
    # a game-only checkout has no console: the build still works (console routes answer 404, game tests run) ...
    gone = {"CONSOLE_DIR": str(tmp / "no-console-here")}
    assert "function consoleApi" not in build(tmp / "without.js", **gone)
    # ... but a deploy of such a build is refused (never a production site without its console)
    r = subprocess.run([shutil.which("bash") or "bash", "cf/tools/deploy.sh"], cwd=GAME, capture_output=True, text=True, env={**os.environ, **gone, "DEPLOY_ENABLED": "1", "DEPLOY_BRANCH": "main"})
    assert r.returncode == 1 and "console folder missing" in r.stdout, r.stdout + r.stderr

# 4b. the console suites live with the console (INFRA CI runs them); the game suites need nothing from tools/ (the game-only tree, #1369)
SUITES = CON / "tests"
assert all((SUITES / f).is_file() for f in ("run.sh", "lib.js", "api.test.js", "console.test.js")), "console suites missing from tools/console/tests/"
if GAME.is_dir():  # game-tree-ok
    assert not (GAME / "tests" / "console.test.js").exists(), "console.test.js is still a game suite"
    run_sh = (GAME / "tests" / "run.sh").read_text(encoding="utf-8")
    assert '"console desktop"' not in run_sh and '"console phone"' not in run_sh, "the game run.sh still runs the console suites"
    game_tests = [f.name for f in sorted((GAME / "tests").glob("*.js")) if re.search(r"""['"]tools['"],\s*['"]console['"]|['"][^'"\n]*tools/console[^'"\n]*['"]""", f.read_text(encoding="utf-8"))]
    assert not game_tests, "game suites that read tools/console: " + ", ".join(game_tests)
assert "bash tools/console/tests/run.sh" in (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"), "tests.yml does not run the console suites"

# 5. the deploy applies the console migrations from INFRA too, and the Tier R path list names the new place
if GAME.is_dir():  # game-tree-ok
    dep = (GAME / "cf" / "tools" / "deploy.sh").read_text(encoding="utf-8")
    assert '"$CONSOLE_DIR"/migrations/*.sql' in dep, "deploy.sh does not apply the console migrations"
assert "oren2/cf/tools/console_part.js" not in (ROOT / "tools/runner/runner.py").read_text(encoding="utf-8")
assert "tools/console/" in (ROOT / "tools/runner/merge.py").read_text(encoding="utf-8")
print("PASS test_console_path")
