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
- Until the old site is removed the watchdog also READS the old site's answers (`console_mirror.old_conf` / `pull`, from `old_url`, `old_read_key`): an answer given on the old phone page is still relayed once, a merge-card tap there is checked as always and its receipt goes back to the old site (`old_push_key`). The old site never trips the sync alarm. New questions and notifications exist only on the new site: the owner opens the new address on his phone, adds it to the home screen and turns notifications on (the old subscription cannot move: new keys, new database), and points the chat connector at `<new address>/mcp`. The to-do card `console-own-site` lists these steps and closes only when `/api/console/push-count` on the new site is at least 1.
- The copy goes through `POST /api/console/import` (push key): `INSERT OR IGNORE`, so a second run copies nothing twice and an answer given on the new site is never changed. The old lists are read through their capped routes (the newest 200 questions, 200 updates, 400 to-dos); older history is not copied. Merge cards are not copied (the watchdog pushes a still-open one again).
- Login is its own task: `docs/console/LOGIN.md` (#3732). Not part of this task: the GitHub webhook secret (`GH_WEBHOOK_SECRET`), the sign-in mail secrets (not needed since #3786: see below), removing the console from the game worker, a paid custom domain.
- Live check after the owner script: `python3 tools/runner/console_copy.py --live` (the new address answers `/api/console/now` with fresh data, the old one still answers).
- Chat connector sign-in (#3786): `/oauth/authorize` shows the button "אישור חיבור (כניסה עם Google)", a same-origin POST (the Strict session cookie is not sent on the cross-site GET from the chat). With a live Google session (login, #3732) it issues the code; without one it answers 403 with a link to `/api/console/auth/start`. The mail-code button appears only where `CONSOLE_OWNER_EMAIL` and `CONSOLE_MAIL_KEY` exist; the own site needs neither. The machine keys never approve. Test: `tools/console/tests/api.test.js` (#3786 lines).
