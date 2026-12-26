# Antigravity CLI (`agy`) on the server (#6183)

Only the server side: install, login, update. **No task runs on it**: `[providers.agy]` is off until its hard stops (#6184), usage limits (#6186) and adapter (#6179) are there. Built and tested with fakes only: no real `agy` was run yet.

## Set up, once, by the owner
As root on the server: `python3 -B <checkout>/tools/owner_scripts/6183_agy_server.py` (the to-do card `agy-server-6183` holds the one command). It makes the user `agy`, installs the program, sets AI credit overages to off, shows the login address and reads the pasted code, and writes `agy.json` (private home folder) only after the check says PASS. `--check` changes nothing and shows the login and credit state; `--undo` logs out and takes back the sudo rule and the settings. Run it again when the login is lost.

## Commands (as the factory's user)
| what | command |
|---|---|
| version, login, AI credits, own user, auto-update | `python3 tools/runner/agy_launch.py check` (one line, PASS or FAIL + why; no model call) |
| only the login: `agy login --status` says yes and it is on disk | `python3 tools/runner/agy_launch.py status` |

`tools/setup/setup.sh` prints the same check line.

## Rules
- **Every start goes through `agy_launch.run()`**, never `agy` directly: its own user (`sudo -n -u agy`, empty environment) and one run at a time (`agy.lock`). Two token refreshes at once can lose the login. A second start is refused (exit 3).
- **The login is kept in a file** (`AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true`): a keyring needs a desktop session. Every check is a new session; it also needs the login on disk, because `--status` alone was reported to say yes on an empty home. After a restart of the server the line says `kept over a restart`.
- **agy never updates itself**: `AGY_CLI_DISABLE_AUTO_UPDATE=true` (only the word `true` works), and its user cannot write in `/opt/agy`. `tool_update.py` updates it once a day: the maker's release list, SHA-512 checked, beside the old version (`/opt/agy/<version>/agy`), then `agy.json` points at it; a failing check points it back with `TOOL-UPDATE-FAILED`. The current and the previous version stay. While an agy run goes on, nothing is updated.
- **AI credit overages off**: `useG1Credits: false` in `~/.gemini/antigravity-cli/settings.json` and `useAiCredits: false` in `~/.gemini/config/config.json` of the agy user. Missing, unreadable or on = the check fails. It reads this server's settings, not the Google account's page. No API key is ever passed on.

## Where the facts come from (read 26 Dec 2026)
Google's own pages could not be opened from the cloud session, so these come from search summaries of guides and public issues; the owner script's check is the first real proof. `agy login`, `--no-browser` and `--status` (0 = signed in, 1 = not): release notes 1.5.28. The release list (`agy_launch.MANIFEST`: version, url, sha512) is the one the official installer reads; it is not documented. One guide reports an account disabled after unattended `agy -p` runs: check the plan's terms before #6185 starts tasks.
