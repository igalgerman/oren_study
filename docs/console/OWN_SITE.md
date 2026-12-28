# The console's own site (#3730)

The owner console runs on its own Cloudflare Pages project `sw-factory` (address `sw-factory.pages.dev`; if Cloudflare says the name is taken the script prints and writes the real address) with its own D1 database `sw-factory`. It holds only the console: the page, `/api/console/*`, the `/mcp` connector and its OAuth, and the GitHub hook part. The game site keeps its own copy until the removal task.

| What | Where |
|---|---|
| Worker bundle (no game route) | `tools/console/make_console_worker.py` (head: `worker_part.js`) |
| Deploy, only when `tools/console/**` changes | `.github/workflows/console-deploy.yml` -> `tools/console/deploy.py` (a green no-op until the project exists) |
| One owner script (creates project + database, makes and sets every key, switches `console.json`, copies once) | `tools/owner_scripts/3730_console_project.py` (`--check`, `--undo`) |
| One-time copy and live check | `tools/runner/console_copy.py` (`--live`) |
| Key store: agents make and store a console-site key by name, never shown (#5728) | `tools/console_key.py`, route `/api/console/key-store`; the owner turns it on once with `tools/owner_scripts/5728_console_key_store.py` (`--check`, `--undo`) |
| Tests | `tools/test_console_worker.py`, `tools/test_console_deploy.py`, `tools/test_owner_script_3730.py`, `tools/runner/test_console_copy.py`, `tools/console/tests/` |

- The watchdog pushes to the `url` in `~/.oren/console.json`; the script keeps the old address and read key there as `old_url` / `old_read_key`, so the old site keeps working and `--undo` puts the old file back.
- #3733: the old site (the game site) now redirects the page and answers 410 on every console door, so the watchdog asks it nothing. The owner opens the new address on his phone, adds it to the home screen and turns notifications on there (the old subscription cannot move: new keys, new database), and points the chat connector at `<new address>/mcp`. The to-do card `console-own-site` lists these steps and closes only when `/api/console/push-count` on the new site is at least 1.
- The copy goes through `POST /api/console/import` (push key): `INSERT OR IGNORE`, so a second run copies nothing twice and an answer given on the new site is never changed. The old lists are read through their capped routes (the newest 200 questions, 200 updates, 400 to-dos); older history is not copied. Merge cards are not copied (the watchdog pushes a still-open one again).
- Login is its own task: `docs/console/LOGIN.md` (#3732). Not part of this task: the GitHub webhook secret (`GH_WEBHOOK_SECRET`), the sign-in mail secrets (not needed since #3786: see below), removing the console from the game worker, a paid custom domain.
- Live check after the owner script: `python3 tools/runner/console_copy.py --live` (the new address answers `/api/console/now` with fresh data, the old one answers 410).
- Chat connector sign-in (#3786): `/oauth/authorize` shows the button "אישור חיבור (כניסה עם Google)", a same-origin POST (the Strict session cookie is not sent on the cross-site GET from the chat). With a live Google session (login, #3732) it issues the code; without one it answers 403 with a link to `/api/console/auth/start`. The mail-code button appears only where `CONSOLE_OWNER_EMAIL` and `CONSOLE_MAIL_KEY` exist; the own site needs neither. The machine keys never approve. Test: `tools/console/tests/api.test.js` (#3786 lines).

## The old address on the game site (#3733)

- The game worker (`oren2/cf/tools/make_worker.py`, `oldConsole`) no longer serves the console: `/console`, `/console/` and `/console.webmanifest` answer 302 to the console's own address (the page, so a bookmark or the home-screen icon finds it); `/api/console/*`, `/mcp`, `/oauth/*`, `/.well-known/oauth-*`, `/api/gh-webhook` and `/api/gh-events` answer 410 with `{"error":"moved","use":"<new address + path>","hint":...}`. The target is the `CONSOLE_URL` variable of the game project (a https `*.pages.dev` address), else `https://sw-factory.pages.dev`.
- Every hit is counted in the game database (table `old_console_hits`, migration `oren2/cf/migrations/0020_old_console_hits.sql`; not the journal's added entries): one row per route kind (page, api, mcp, hook) and hour, the kind only, never a path, a query or a key. Read the count with `python3 tools/runner/old_console_hits.py` (`QUIET` = no hit in 7 days).
- The watchdog no longer asks the old site anything (no answer relay, no receipts): every ask would be a counted hit, and nothing can be answered there any more.
- Removal (the follow-up #3792, only after `old_console_hits.py` says QUIET and #3733 has been merged for 7 days): take the console paste out of `make_worker.py` and the console folder check and migrations loop out of `deploy.sh`; the game worker test then proves there is no `/api/console` route. The old console tables in the game D1 are NOT deleted by this (an irreversible delete: a separate owner item). The pending owner script `3445_factory_read_key.py` and its to-do card go with it.
- CI: `tools/test_old_console_address.py` fails on any file that names the old address with a console route.

## Key store (#5728)

A new key for a door of this site needs no owner script: an agent runs `python3 tools/console_key.py <NAME>`. It makes a random key, stores it through the site's write-only route and keeps this machine's copy in `<private folder>/console_keys/<NAME>` (this user only); tools read it there. The value is never printed.

- The route `POST /api/console/key-store` takes only its own token (`CONSOLE_STORE_TOKEN`), which opens no other door. It is not a Cloudflare token. The owner makes it once: `tools/owner_scripts/5728_console_key_store.py`. Without it the command changes nothing and names that one command.
- Only the names in `CON_STORE_NAMES` (`tools/console/console_part.js`) can be stored. Never add a key that decides who the owner is or speaks for him: the answer key, the sign key, the sign-in secrets, the push key, the hook secret, the store's own two.
- A new door: in the same PR add its key's name to `CON_STORE_NAMES` and read the key with `conSiteKey` (the site secret first, then the store).
- No route returns a stored value. Values are encrypted in the table `site_keys` with the site secret `CONSOLE_STORE_SEAL`. This is weaker than a site secret: whoever has both the database and that secret can read them.
- A stored key is replaced only with `--replace`. A name that is also a site secret is refused: the site secret wins.
- Tests: `tools/console/tests/api.test.js` (key-store lines), `tools/test_console_key.py`, `tools/test_owner_script_5728.py`.
