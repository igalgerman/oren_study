# The console's own site (#3730)

The owner console runs on its own Cloudflare Pages project `sw-factory` (address `sw-factory.pages.dev`; if Cloudflare says the name is taken the script prints and writes the real address) with its own D1 database `sw-factory`. It holds only the console: the page, `/api/console/*`, the `/mcp` connector and its OAuth, and the GitHub hook part. The game site keeps its own copy until the removal task.

| What | Where |
|---|---|
| Worker bundle (no game route) | `tools/console/make_console_worker.py` (head: `worker_part.js`) |
| Deploy, only when `tools/console/**` changes | `.github/workflows/console-deploy.yml` -> `tools/console/deploy.py` (a green no-op until the project exists) |
| One owner script (creates project + database, makes and sets every key, switches `console.json`, copies once) | `tools/owner_scripts/3730_console_project.py` (`--check`, `--undo`) |
| One-time copy and live check | `tools/runner/console_copy.py` (`--live`) |
| Tests | `tools/test_console_worker.py`, `tools/test_console_deploy.py`, `tools/test_owner_script_3730.py`, `tools/runner/test_console_copy.py`, `tools/console/tests/` |

- The watchdog pushes to the `url` in `~/.oren/console.json`; the script keeps the old address and read key there as `old_url` / `old_read_key`, so the old site keeps working and `--undo` puts the old file back.
- The copy goes through `POST /api/console/import` (push key): `INSERT OR IGNORE`, so a second run copies nothing twice and an answer given on the new site is never changed. Merge cards are not copied (the watchdog pushes a still-open one again).
- Not part of this task: login, the GitHub webhook secret (`GH_WEBHOOK_SECRET`), the sign-in mail secrets, removing the console from the game worker, a paid custom domain.
- Live check after the owner script: `python3 tools/runner/console_copy.py --live` (the new address answers `/api/console/now` with fresh data, the old one still answers).
