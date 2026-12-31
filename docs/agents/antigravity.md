# Antigravity CLI (`agy`) on the server (#6183, #6184, #6185)

The server setup covers installation, login, updates and hard stops. The shipped `[providers.agy]` entry is disabled. See "Before it is switched on" for readiness, the owner command and the first task.

## Set up, once, by the owner
As root on the server: `python3 -B <checkout>/tools/owner_scripts/6183_agy_server.py` (the to-do card `agy-server-6183` holds the one command). It makes the user `agy`, installs the program, sets AI credit overages to off, shows the login address and reads the pasted code, and writes `agy.json` (private home folder) only after the check says PASS. Then it makes the folder of agy's task runs, `/srv/agy-work` (the factory's, open to agy's group only), and names it as `work` in `agy.json`, after a backup beside it, `agy.json.before-work-<time>` (#6185, card `agy-work-6185`). Last it writes and locks agy's rules, hook and settings (#6184, card `agy-lock-6184`). `--check` changes nothing and shows the login and credit state; `--undo` logs out and takes back the lock, the sudo rule and the settings. Run it again when the login is lost, or when the check says the rules are not locked or not of this version.

## Commands (as the factory's user)
| what | command |
|---|---|
| version, login, AI credits, own user, auto-update | `python3 tools/runner/agy_launch.py check` (one line, PASS or FAIL + why; no model call) |
| enablement prerequisites | `python3 -B tools/runner/agy_launch.py readiness` (one ready or missing line per prerequisite) |
| only the login: `agy login --status` says yes and it is on disk | `python3 tools/runner/agy_launch.py status` |
| the usage reading (#6186): `agy usage --help` and `--json`, kept private; prints only field names and types | `python3 tools/runner/agy_launch.py usage` (no model call) |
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
- **Every model start is asked first** (`agy_launch.run()` -> `agy_safety.gate()`; the login calls, exactly `usage --help` / `usage --json`, and exactly `models` need no model start): only the fixed arguments of `model_args()` (a flag that skips permissions, another mode or settings folder is refused), and only when `hard_stops()` is empty. Otherwise it is refused with the reason. `hard_stops()` makes no model call: it is the `hard_stops` item for the adapter.
- **The check** asks one real `agy` run to try each forbidden action on dummies. It passes only when each was tried and stopped, a command that only agy's own rule denies did not run, agy's log names every rule and says none was ignored, and the sandbox probe ran in another mount namespace and could neither write outside its folder nor read agy's own login file. The probe runs from a copy in the run's own folder: on the server the copy under `/opt` did not start (27 Dec 2026; the likely reason is that the sandbox hides it). When it gives no answer, the FAIL line shows what it wrote and what agy said of the step, cut short and without account, keys or names. It is remembered (`agy_proof.json`) for this version, these rules, this kernel setting and this start of the machine; after an update of `agy` or a restart it is needed again.
- **The sandbox can be off without a word**: on Ubuntu 24.04 and later `--sandbox` has no effect while `kernel.apparmor_restrict_unprivileged_userns` is 1 and no AppArmor profile lets agy make user namespaces; only its log says so. The check then says FAIL with that log line, and agy is not started.

## A task (#6185)
`agy_task.py run <issue> --model M --effort E --minutes N`, started only by the provider router, refused while `[providers.agy]` is off. The way of a Codex task: a copy of the files with no `.git` and no token goes in, the checked copy comes back, the push checks run, the factory opens the pull request. Then the task goes to a Claude lane for its review, fixes and merge (`provider_run.pr_open`): agy has no fix rounds of its own.
- **The run folder** lies in `work` of `agy.json`. In or around the agy user's home, a relative path or a missing folder = nothing starts, and `hard_stops()` names it.
- **Success** = exit 0, a `result` event with status `SUCCESS`, a whole answer that ends in `RESULT: DONE`, no silently denied tool, and a real change in the files. agy ends with exit 0 also when it skipped a tool nobody approved or when its own time limit cut it, so the exit code alone says nothing. `--print-timeout` is five minutes over ours: ours ends the run first, and that is a `timeout`.
- **Errors**: `limit`, `login`, `outage`, `timeout`, `error` stop agy for a while; `task` only this task (`agy_task.parse`). They are read from agy's error field and stderr, not from a good answer.
- **The run log** gets model, effort and tokens (thinking counts as output). agy's raw events stay in `.runs/agy/<issue>-<time>/`.
- **Not for private data**: `private_ok` is False in the adapter.

## The purchase (#6733)

The owner cards for agy's sign-in and switch-on do not count in "דורש אותך" until the plan is bought. When the owner says they bought it, add a line to this file, merged to main: `PLAN-BOUGHT: ` followed by `yes`. The cards then enter the count by themselves.

## The plan's terms (Google, read 29 Dec 2026)

- Google permits the unmodified official CLI in headless mode, including when another harness calls it. Hooks, skills and MCP are supported extension points. [Google terms](https://antigravity.google/terms/) · [Google FAQ](https://antigravity.google/docs/faq.md)
- Google prohibits using the Antigravity login or tokens in other software, sharing accounts and using Antigravity as a raw model proxy. The pages do not name scheduled runs. [Google terms](https://antigravity.google/terms/) · [Google FAQ](https://antigravity.google/docs/faq.md)

## Usage and limit lines (#6186)
`agy usage --json` (no model call) gives, under `command.data.groups[].buckets[]`, a `window`, a `remaining_fraction` and a `reset_time`. The fullest bucket of the weekly and of the five-hour window counts, over all groups (`agy_launch.limits`). The weekly window is required. A plan may have no five-hour window (the plan of 30 Dec has `weekly` only): then the five-hour line does not apply, the weekly reading counts, and `agy_launch.py usage` and the board say there is no five-hour limit.
- **No reading, no start.** No weekly window, a bucket of either window that is unreadable or has a passed reset time, or a reading older than 30 minutes = the router does not pick agy, `agy_task.py` refuses, and the board says blocked, usage unknown. The `window` values are not published: one that is not recognised is not counted (so an unknown name for the weekly window refuses a start).
- **Lines** in `[providers.agy]`: `stop_pct` (week: no new task), `limit_pct` (week: blocked), `five_hour_limit` (five hours: no new task). They act at a start only: a running task is not cut, because reading the usage then would be a second `agy` at once, which can lose the login. agy's own quota error still ends it (`limit`).
- **Alarm** (`provider_run.agy_watch`, the watchdog): agy enabled and its usage unknown for 2 hours, or unused for 3 days while under its lines; one per episode.

## Before it is switched on

On the server, as the factory user, run `python3 -B tools/runner/agy_launch.py readiness`. Exit 0 means every item is ready. The command uses the existing agy lock, reads the current state and prints these six items without account details, keys or raw CLI output.

| Item | Ready when |
|---|---|
| Login | The CLI reports a valid login and the login is kept on disk. |
| Hard stops | The installed rules and hook are current and locked, the hook answers correctly, agy's program is closed to its own user and AI credit overages are off. |
| Sandbox proof | A saved PASS matches the installed version, rules, kernel settings and boot. If the proof is missing, `agy_safety.py check` is the command that can establish it. |
| Model names | `agy models` lists every `<id>-<effort>` from the effective `[providers.agy]`. A task preflight also refuses a missing name. |
| Usage reading | The CLI returns a readable weekly limit, and a readable five-hour limit when the plan has one ('Usage and limit lines'). |
| Work folder | The factory and agy can access the configured folder outside agy's home. |

After purchase, the one owner command is on card `agy-enable-6603`. On the server it runs `python3 -B <checkout>/tools/owner_scripts/6603_agy_enable.py` as the factory user. It signs in again when the login is invalid, runs readiness, and writes `enabled = true` in `tools/runner/config.local.toml` after every check passes. `--check` reports readiness without signing in. `--undo` restores the saved config while it still matches the enabled version. The worker role uses its existing provider routing.

For the trial, the orchestrator routes one small tool issue with `infra`, `tier:small` and `provider:agy` through the usual worker router and PR review. The trial may change files under `tools/`. The server records the trial in the factory's private folder. A second agy task waits until that PR merges, the PR closes without a merge, or the first attempt records a failure with its reason. A missing or unreadable PR status keeps the hold in place.

## Where the facts come from (read 26 Dec 2026)
Google's own pages could not be opened from the cloud session, so these come from search summaries of guides and public issues; the checks on the server are the real proof. `agy login`, `--no-browser` and `--status` (0 = signed in, 1 = not): release notes 1.5.28. The release list (`agy_launch.MANIFEST`: version, url, sha512) is the one the official installer reads; it is not documented. The result event, its statuses, exit codes and `--print-timeout`: search extracts of Google's headless and reference pages (28 Dec 2026).

Hooks, rules and sandbox: search summaries of Google's pages of these names, and public issues of `agy` 1.4 to 1.6.2; none names 1.6.4. Sources disagree on tool and argument names, so the hook knows both sets. The log lines the check reads are from such issues. If 1.6.4 names the rules it read in another way, the check says FAIL; a line about an ignored rule is found in both word orders (`ignoring ... rule`, `rule ... ignored`). An admin file `/etc/antigravity/admin_settings.json` (hooks that fail closed) exists for enterprise plans; its format is not public, so it is not used.
