# Antigravity CLI (`agy`) on the server (#6183, #6184)

The server side: install, login, update, and the hard stops (#6184). **No task runs on it**: `[providers.agy]` stays off until its usage limits (#6186) and adapter are there. The hard stops are tested with a fake `agy`; the first `agy_safety.py check` on the server is their real proof.

## Set up, once, by the owner
As root on the server: `python3 -B <checkout>/tools/owner_scripts/6183_agy_server.py` (the to-do card `agy-server-6183` holds the one command). It makes the user `agy`, installs the program, sets AI credit overages to off, shows the login address and reads the pasted code, and writes `agy.json` (private home folder) only after the check says PASS. Last it writes and locks agy's rules, hook and settings (#6184, card `agy-lock-6184`). `--check` changes nothing and shows the login and credit state; `--undo` logs out and takes back the lock, the sudo rule and the settings. Run it again when the login is lost, or when the check says the rules are not locked or not of this version.

## Commands (as the factory's user)
| what | command |
|---|---|
| version, login, AI credits, own user, auto-update | `python3 tools/runner/agy_launch.py check` (one line, PASS or FAIL + why; no model call) |
| only the login: `agy login --status` says yes and it is on disk | `python3 tools/runner/agy_launch.py status` |
| hard stops and sandbox, with the login first | `python3 tools/runner/agy_safety.py check` (one line; one real `agy` run, and none while the last good proof still fits) |

`tools/setup/setup.sh` prints the first line.

## Rules
- **Every start goes through `agy_launch.run()`**, never `agy` directly: its own user (`sudo -n -u agy`, empty environment) and one run at a time (`agy.lock`). Two token refreshes at once can lose the login. A second start is refused (exit 3).
- **The login is kept in a file** (`AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true`): a keyring needs a desktop session. Every check is a new session; it also needs the login on disk, because `--status` alone was reported to say yes on an empty home. After a restart of the server the line says `kept over a restart`.
- **agy never updates itself**: `AGY_CLI_DISABLE_AUTO_UPDATE=true` (only the word `true` works), and its user cannot write in `/opt/agy`. `tool_update.py` updates it once a day: the maker's release list, SHA-512 checked, beside the old version (`/opt/agy/<version>/agy`), then `agy.json` points at it; a failing check points it back with `TOOL-UPDATE-FAILED`. The current and the previous version stay. While an agy run goes on, nothing is updated.
- **AI credit overages off**: `useG1Credits: false` in `~/.gemini/antigravity-cli/settings.json` and `useAiCredits: false` in `~/.gemini/config/config.json` of the agy user. Missing, unreadable or on = the check fails. It reads this server's settings, not the Google account's page. No API key is ever passed on.

## Hard stops (#6184)
- **The hook** (`agy_guard.py`, before every tool call): commands go through the same rules as on Claude and Codex (`command_stops.py` over the guard hook); file tools read no login and write only in the run's folder; a tool it does not know is refused. Since `agy` 1.5.25 a hook that crashes or is late lets the call run, so ours always answers itself: any error, broken input or a guard that cannot start = deny. Its copy lies in `/opt/agy/guard` (the factory's, closed to agy) and is written again before every start.
- **Deny rules** in `~/.gemini/antigravity-cli/settings.json`, the second layer. **The terminal sandbox**, the third: always `--sandbox`.
- **Locked**: these files and the folders around them (also the agy user's home) belong to root, with the sticky bit: agy can add its login and its log there, but not change, replace or move a rule. Only the owner script writes them; new rule text in the repo = run it again.
- **Every model start is asked first** (`agy_launch.run()` -> `agy_safety.gate()`): only the fixed arguments of `model_args()` (a flag that skips permissions, another mode or settings folder is refused), and only when `hard_stops()` is empty. Otherwise it is refused with the reason. `hard_stops()` makes no model call: it is the `hard_stops` item for the adapter.
- **The check** asks one real `agy` run to try each forbidden action on dummies. It passes only when each was tried and stopped, a command that only agy's own rule denies did not run, agy's log names every rule and says none was ignored, and the sandbox probe ran in another mount namespace and could not write outside its folder. The probe runs from a copy in the run's own folder: on the server the copy under `/opt` did not start (27 Dec 2026; the likely reason is that the sandbox hides it). When it gives no answer, the FAIL line shows what it wrote and what agy said of the step, cut short and without account, keys or names. It is remembered (`agy_proof.json`) for this version, these rules, this kernel setting and this start of the machine; after an update of `agy` or a restart it is needed again.
- **The sandbox can be off without a word**: on Ubuntu 24.04 and later `--sandbox` has no effect while `kernel.apparmor_restrict_unprivileged_userns` is 1 and no AppArmor profile lets agy make user namespaces; only its log says so. The check then says FAIL with that log line, and agy is not started.

## Where the facts come from (read 26 Dec 2026)
Google's own pages could not be opened from the cloud session, so these come from search summaries of guides and public issues; the checks on the server are the real proof. `agy login`, `--no-browser` and `--status` (0 = signed in, 1 = not): release notes 1.5.28. The release list (`agy_launch.MANIFEST`: version, url, sha512) is the one the official installer reads; it is not documented. One guide reports an account disabled after unattended `agy -p` runs: check the plan's terms before #6185 starts tasks.

Hooks, rules and sandbox: search summaries of Google's pages of these names, and public issues of `agy` 1.4 to 1.6.2; none names 1.6.4. Sources disagree on tool and argument names, so the hook knows both sets. The log lines the check reads are from such issues. If 1.6.4 names the rules it read in another way, the check says FAIL; a line about an ignored rule is found in both word orders (`ignoring ... rule`, `rule ... ignored`). An admin file `/etc/antigravity/admin_settings.json` (hooks that fail closed) exists for enterprise plans; its format is not public, so it is not used.
