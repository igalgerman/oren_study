# After the move: the PC window, what stays, what does not work yet (#5327, part of #5303)

The move is `python3 tools/move/switch.py to NAME`, the way back is `switch.py back` (#5326; settings: the top of `tools/move/switch.py`).
Most of this was written before there was a second machine: all tests use fakes, and `hc` itself was not available where it was written. What was seen on the real server since is said at its own line (24 Dec 2026: the tab label, under "Which sessions show").

## The PC window: herdr's remote machines (#5510)
The PC is only the window: its herdr app has the server as a machine, so the owner sees the server's live sessions (orchestrator, inbox, inspector, executor, workers) and types into them.
- **Settings on the PC** (`config.local.toml`, under `[machines.<name>]`): `switch` (the move), `open` (messages, `link.py serve`), `herdr` (the server's ssh host). On the server: `this_machine` and the same machine names.
- **Registering:** `switch.py to` runs `hc machine add <herdr> --name <name>` (after `hc machine ls`) before it moves anything, and refuses the move when that fails. By hand: `python3 tools/move/window.py` (`--check`: says what is missing). Both setup scripts run it too.
- **Which sessions show:** `show_sessions` in the settings of the machine that runs the factory (default `["inspector"]`; names or patterns such as `"orchestrator"`, `"issue-*"`). The others start with no tab, in the background: open one with `hc attach <name>`. **A server without the herdr app** has no spaces. The PC's herdr app lists no tab for a server session without a `herdr.space` label (seen on the real server, herdr 0.1.23; `hc ls` still lists it as `server/<address>`), so each listed session starts there with the label `herdr.space=factory`: it shows under the machine `server`, in a space named after its folder, also after a restart or a handoff. The others get no label and stay in the background. This covers the roles and the sessions the runner names; owner task tabs and the governor tab do not read `show_sessions` and get no label there. Not tried yet: the phone view. A change takes effect at the session's next start (`python3 tools/runner/recover.py refresh <role>`).
- **Messages:** `msg.py` works role to role on the server. From a PC session, a control role is found on the server by the move mark. The server never has to reach the PC: the PC collects (`away_view.py`, once a minute).
- **Sounds:** the PC plays the same blocked and done sounds as before (`tools/herdr/sounds/`) for the sessions in the server's `show_sessions`; background ones are silent. `away_view.py` compares each session's status with the last look, once a minute: a sound can come up to a few minutes late, two changes at once give one sound (blocked wins), and a change that came and went between two looks gives none. herdr 0.1.23 has no command for this, so `window.py` plays them with Windows' own player. Not heard yet on the owner's PC.
- **The board and lanes:** `away_view.py` also asks the server for its board (read only) and writes `.runs/board.json`, `.runs/panel/board.json` and `.runs/away_view/`; the board view and the oren-lanes pane show the server's. With the link down and the last data over 5 min old, or when the server stops writing for 10 min, they show one line with the time of the last data; a shorter gap keeps the last data with its age (#5749). `switch.py to` starts it; after a restart of the PC the heartbeat check starts it (every 5 min); it ends by itself after `back`. Log: `.runs/away_view.log`.

## The owner's approvals move with the factory (#5551)
`~/.oren/owner_auto/approved.json` and `self_managed.json`, and the allow-list approval `~/.oren/owner_apply/approved.json` (#5585), are copied both ways, so a rule he turned on stays on after a move. The machine the factory ran on decides: a rule turned off there is off on the other one too (the removed file is kept once in `.runs/before_move`).

## Notes that name the kid (#5604)
A copied file that names the kid stays on its machine. Exception, the owner's decision of 24 Dec (copies to his own server and into his encrypted backup only): the exact files of `NAME_OK` in `tools/backup/backup.py` (one list; `tools/move/switch.py` and the backup use it) skip that one check. The secret, path, not-text and play-data checks still apply to them. A new entry needs his word. The backup has the entry `executor_queue` also without a line in `backup.toml`.

## The phone: herdr's own app, with the PC off (#5303)
The official app is `dev.herdr.app` on Google Play. It connects to the server by itself, not through the PC. From its store page: it takes a machine's name or address and makes its own SSH key on the phone; that key is added to the machine once (or Tailscale SSH is used and there is no key to add). Not tried yet with this server.
1. In the app: add a machine with the server's address and the user `factory`; copy the public key it shows.
2. On the PC: `ssh factory "cat >> .ssh/authorized_keys"`, paste the key, Enter, then Ctrl+Z and Enter (the end of the input on Windows).
3. The login watch does not know the new key and sends one alarm with its fingerprint. If it was the phone, add it as root: `ssh root@SERVER "echo 'factory SHA256:...' >> /etc/factory-harden/expected_logins"`.
4. Check: with the PC off, open the inspector in the app and type `git status`; it answers.

The app shows the sessions of `show_sessions`. Way back: delete the key's line from `~/.ssh/authorized_keys` on the server.

## Who updates what (#5715)
| What | Server (the factory) | PC (the factory moved away) |
|---|---|---|
| The factory's code | the watchdog, every minute | `away_care.py`, at most once an hour: `git ls-remote` for main only; when main moved, `git fetch` + fast-forward; local changes are never overwritten; it cannot update = one alarm to the orchestrator |
| Claude Code | `tool_update.py` daily, from the watchdog. Role sessions always run, so the new version is installed beside the old one (`~/.local/share/factory-claude/<version>`) and only `~/.local/bin/claude` moves; running sessions keep the old files, the next start takes the new | `tool_update.py` daily, from `away_care.py`; skipped while Claude Code runs |
| Codex | `tool_update.py` (only the Codex user's program) | `tool_update.py`; skipped while it runs |
| herdr-core (`hc`) | `tool_update.py`: `hc update`; with `herdr_update_live = false` (config.toml) only when no local terminal runs. The role sessions always run there, so while it is false expect one `HERDR-NOT-UPDATED` alarm per release. Action (orchestrator): run `hc update` at the next planned factory restart, from a plain shell with no terminal running | the same rule |
| git, gh and other system packages | unattended-upgrades (Ubuntu) | the owner's Windows, not the factory |

`hc update` has not been tried with running terminals, so `herdr_update_live` is false and it is never run while one runs. Its own help says "terminals keep running". The live test, once, on the PC (never first on the server): start a throwaway terminal that writes the time to a file every second (`hc run --bg --name upd-test ...`), run `hc update --version <an older release>` and then `hc update`; after each, `hc --version` must have changed, `hc ls --all --json` must still show `upd-test` running and the file must still grow. Passed: note it on #5715 and set `herdr_update_live = true` in config.toml by PR. Failed: leave it false; the hold and the alarm stay. The latest herdr-core version is the field `version` of `https://releases.herdr.dev/core/latest.json` (no login; if unreadable, `TOOL-UNREADABLE` after 3 days). A tool that was never checked on a machine is checked at the next watchdog tick, not a day later.

On the PC the beatcheck timer (every 5 min) starts `away_care.py`; no watchdog, runner, model or staying loop. Each check is one child process: hidden, below-normal priority, never two at once, a hard limit (code 3 min, tools 30 min) that also ends its child processes. Log with run time and CPU seconds: `.runs/away_care.log`; by hand: `python3 tools/runner/away_care.py measure`. Tool status: `python3 tools/runner/tool_update.py status` on each machine.

## Later actions
No `systemd-run` for something that must happen later (a restart deletes it): use `python3 tools/runner/localcfg.py temp KEY VALUE --until "YYYY-MM-DD HH:MM"` (Israel time; the watchdog ends it), or a unit file with `Persistent=true`.

## PC off
The runner, watchdog, role sessions, workers, their timers and the daily backup run on the server and need nothing from the PC. While the PC is off:

| Needs the PC | While it is off |
|---|---|
| The PC's own code and tool updates (above) | they wait and run when the PC is back |
| The window: herdr, board, lanes pane | nothing to look at from the PC; the phone (Claude app remote control, push, Slack) still works |
| The blocked and done sounds | none; the phone push still comes |
| A message from a server role to a PC session | waits on the server, delivered when the PC is back |
| Jobs that read the play log | nothing changes: they run on the server, by their own timers (below) |
| Device and browser checks, PC-setting owner scripts | wait |

## What stays on the PC
| What | Why |
|---|---|
| Playing the game | the kid plays in the PC's browser |
| Device and browser tools (checks on a real phone or tablet, the owner's own browser, herdr-app and its board) | they drive things plugged into or open on the PC |
| Owner scripts that change the PC (kind `pc-setting` and any that edits a PC setting, task or herdr) | the setting is on the PC |
| Desktop popups | they are the PC's desktop; server sessions do not reach it. The blocked and done sounds do (above), while the PC is on |

## The play log moves to the server, apart from the factory (#5516, owner 23 Dec)
The play log and its review jobs run on the server, so they run with the PC off. They are the game project's private data, not the factory's:
- **Its own user `play-data`**, with a folder only it can open (`/home/play-data`, mode 0700), its own read key (`/home/play-data/private/read.env`), the parent key (`/home/play-data/private/diag.key`, it writes the health page on the site), its own copy of the code and its own Claude login. The factory user, the roles and the workers cannot read any of it.
- **Its own timers** (systemd, Israel time): the daily archive 06:10, the parent digest 06:25, the game health check every hour, the play review 23:30, the weekly health review Sunday 20:30. Each one is `tools/move/data_jobs.py <job>`.
- **Nothing leaves that folder:** what a job prints and the reports stay in `/home/play-data/private/logs` and `.../reports`; the system journal gets one line per job (ok or failed). That user has no GitHub login.
- **The factory's watchdog there skips these jobs** (any machine whose `this_machine` is not `pc`): one log line and no missing-report alarm. While a `play-data-*.timer` there is not enabled, one `PLAY-JOBS-OFF` alarm a day goes to the orchestrator (watchdog step `play_jobs_tick`, #5698).

Setup, once, on the server from the factory's checkout: `sudo python3 tools/move/data_user.py --check`, then without `--check`. It prints as MISSING what only the owner puts in: the read key, the parent key (for the health page on the site) and the Claude login, each with its command. The factory user has no sudo, so from the PC: `ssh -t -o User=root factory python3 -B ~factory/factory/a/tools/move/data_user.py --factory factory` (`--check` first). The owner's to-do card for it (#5698) closes by itself when the timers are enabled and the hourly health job has succeeded (that job counts as failed while the parent key or the Claude login is missing).
It refuses, changing nothing, when the factory user could read the data anyway (in the `play-data`, `root`, `disk`, `docker` or `lxd` group, or sudo without a password). The one sudo rule it accepts is the Codex one (start programs as the user `codex` only, `codex.md`), and then the Codex user is checked the same way.

**Its code does not update by itself** (#5980): the jobs run the version put there at setup. To move it to the newest main, run the setup command with `--update` (`--check --update` first: it says from which version to which).

Not done on the server: no tasks or red alarms are filed from the health check or the reviews (that user has no GitHub login), the weekly owner page shows no data for the game (`owner_weekly.py` reads the health page, which is with the `play-data` user), the weekly round can count waiting lines of `seen-in-play.md` as unseen after real play too (`tools/seen_in_play.py` finds no play days there), and nothing tells anyone when a job fails (`systemctl list-timers 'play-data-*'`, `journalctl -u 'play-data-*'`).
When the factory is back on the PC, its watchdog runs the jobs there as before; the server's timers keep running until switched off (`sudo systemctl disable --now play-data-{archive,digest,health,review,weekly,saves-copy}.timer`).

## What does not work after the first move
- **Codex** (#5324): the code runs on Linux, but it was never tried on a real machine, and it stays off there (`providers.for_machine`) until the owner's setup made the Codex user and its settings file (`codex.md`, "On Linux"). Until then: no Codex worker, reviewer, tester, automatic Codex pass or Codex owner task.
- **Messages between the two machines** (#5322, #5510): built, never tried on a real link.
- **Jobs that need one of these:** the Codex jobs of the first line; any hand-off from a session on the PC that needs one of them.
- **Running two machines side by side** (#5323, #5325): built, never tried on a real second machine ("Workers on another machine" below; docs/setup.md, "Split the factory over machines").
- **The alarm for a down server or an expired login there** (`tools/move/alive.py`): the PC's watchdog asks the server, and it does not run while the factory is away, so this alarm never comes then.
- **The PC's installed board view is not updated** while away (the checkout is, above). After a change to the board: `sh tools/herdr/factory-board/install.sh`. `switch.py back` also updates the checkout first (fast-forward to origin/main; if that fails it changes nothing and says why).

## Move in stages (#5303)
One stage at a time: do it, pass its test, and only then the next. If the test fails, take the way back. Runner lanes do not move alone: the control block moves only as a whole.

| Stage | What moves | How | Test before the next stage | Way back |
|---|---|---|---|---|
| 0 | Nothing | every setup script with `--check`, then `switch.py to server --check` | nothing is `MISSING`; the last one says `ready; nothing was changed` | none needed |
| 1 | One owner task | `worker_machines = ["server"]` in the PC's `config.local.toml`, then `owner_task.py start --where server ...` | its result comes back to the role that asked, and its PR is merged from the PC | `owner_task.py move-to <issue> local`, then `worker_machines = []` |
| 2 | Codex (optional) | the setup of `codex.md`, "On Linux"; then the `codex` group: docs/setup.md, "Split the factory over machines" | on the server `codex_launch.py check` says PASS and one Codex run ends with a PR; on the PC `placement.py` shows `codex` as held by the server | the same steps with `codex` back on the PC, then `placement.py clear` |
| 3 | The whole control block, with all that is left | no split any more (docs/setup.md, "Back to not split"); then `switch.py to server` | "Right after the switch" below, with the PC off for an hour | `switch.py back` |

## Workers on another machine (#5325)
The factory stays where it is and gives another machine single owner-task workers. Default: none. Code: `tools/runner/worker_place.py`; never tried on a real second machine.
- **On:** in `config.local.toml` of the machine that holds the owner-task workers: `worker_machines = ["server"]` (names of `[machines]`; that machine needs an `open` command here). The other machine needs the same machine names and its own `this_machine`. A third machine = one more name.
- **Use:** `owner_task.py start --where server ...`; `follow-up`, auto-close and `keep-open` as always. `owner_task.py move-to <issue> server|local` stops the worker and starts it fresh there from its progress file; its own place = only a fresh start. It refuses while the worker is in a turn, has no progress file, or has commits or changes that are not pushed.
- **There:** once a minute the holder asks for the tabs. The same call gives the ~120k notice and the restart there. The stuck ladder does not type into a tab there; an idle one raises the normal idle alarm.
- **Results:** the worker's `msg.py` line goes back to the machine that ordered it. `card_now.py` there asks nothing: it hands the PR to the orchestrator where merging is.
- **Messages to it:** use `follow-up`: it is typed there at once. A `msg.py` message is only stored there; it is typed only if a watchdog runs on that machine.
- **No answer:** the worker runs on and shows as `[server: unreachable]`; after 10 min one `OWNER-WORKER-UNREACHABLE` alarm. Nothing is closed, restarted or started for it. A start whose answer was lost counts as started until that machine says otherwise. A move whose start got lost: the holder keeps the progress; run `move-to` again when the machine answers.
- **Back as before:** `worker_machines = []`: no new worker goes there. One that is still there is looked after until it ends, or `move-to <issue> local`.
- **Lane workers:** the default stays cloud. `local_lanes` in `config.local.toml` of the machine that runs the runner is the number of lane workers on that machine. Compare: `python3 tools/runner/stats.py --machines` (runs, first review passed, minutes, tokens; local runs report no tokens, so `-`).

## Owner questions and one-command owner actions after the move
- **Questions** are asked by the factory on the other machine: the pinned GitHub issue as today, and the console card **only if `~/.oren/console.json` is set up there** (the move copies no key). The board's question rows and dialog open the console from the PC's browser as today.
- **Answering:** on the console card (the watchdog there pulls the answer), or in the chat with the inspector, which now runs on the other machine: open its terminal there. The inspector-chat answer check on Linux is untested.
- **One-command owner actions** (`python3 tools/owner_run.py --cmd <id>`): run it in a terminal on the machine where the factory is, not on the PC. A command copied from the board is for that machine. Exception: scripts that change the PC run on the PC. On the server the command says where to paste it, and a PC-only script (`pc_only` in the registry) says it runs on the PC and is not run there.
- **Not yet:** there is no way to run a command on the other machine from the board or the console with one tap. Owner to-do "done" checks that look for a file in the PC's private folder do not see it from there.

## First day: everything still untested
### The owner's commands, in order
Only what needs the owner: money, a login, a key file, root on the server, a setting, or their own eyes and hands. PC commands run in a plain PowerShell terminal in the main checkout; `SERVER` is the server's address. What each script does: docs/setup.md. None of this was tried on a real server.

| # | Step | Command | A good result |
|---|---|---|---|
| 1 | Buy the server (Debian 13 or Ubuntu 24.04, or newer: python 3.12) on the provider's site, with the PC's public SSH key as root's key; tell the inspector the address | `ssh root@SERVER exit` | returns with no password question and no error |
| 2 | Copy the user script to the server | `scp tools/setup/server_users.py root@SERVER:server_users.py` | the file shows 100% |
| 3 | Create the users and base programs | `ssh root@SERVER python3 server_users.py` | `CHANGED` lines, no `FAILED` or `MISSING` |
| 4 | Install herdr core in this root shell, as https://herdr.dev says | `ssh root@SERVER` | `command -v hc` prints `/usr/local/bin/hc` (a copy in root's own folder does not count: the factory user would not find it) |
| 5 | GitHub login of the factory user (after the factory added the `factory` ssh name) | `ssh -t factory gh auth login` | `Logged in as` your account |
| 6 | Logins and keys: in a second terminal, after `cd ~/.oren/`, copy the private files (leave out a name the PC does not have; any other file the setup names goes the same way) | `scp -r app.pem private_names.txt console.json slack drive_token.json factory:~/.oren/` | every file shows 100% |
| 7 | Machine settings on both sides | `python tools/owner_scripts/5605_machines.py` | `CHANGED wrote` (again: `nothing to change`) |
| 8 | Claude's permission mode and rules, phone push and instructions, to the server | `python tools/owner_scripts/5514_claude_user.py` | `server: Backup:` and `server: Changed:` lines |
| 9 | Claude login and first-start dialogs: answer them, trust the folder, type `/remote-control` and say yes, accept the permission warning, then leave | `ssh -t factory "cd factory && ../.local/bin/claude"` | a normal prompt, with remote control on |
| 10 | Harden the server (after the factory's setup check in "after step 9" is clean) | `ssh root@SERVER python3 -B ~factory/factory/a/tools/move/harden.py --user factory` | `CHANGED` lines, no `FAILED` or `MISSING` |
| 11 | Switch (after the factory said the switch check is `ready`) | `python tools/move/switch.py to server` | `DONE: the factory runs on server` |
| 12 | Check: one test push arrives on the phone, and the inspector in the PC's herdr answers this typed into it | `git status` | it runs by itself, with no permission question |
| 13 | Check: restart the server | `ssh root@SERVER reboot` | within 5 minutes the PC's board shows the server again, nobody logged in |
| 14 | Check: switch the PC off for an hour | `shutdown /s /t 0` | by phone, the server still starts work |
| 15 | Way back (to try it, and whenever the server must go), then look that the factory runs on the PC. It stays there: after a trial, run step 11 again | `python tools/move/switch.py back` | `DONE: the factory runs on pc` |

The factory does the rest itself and is not asked of the owner:
- After step 3: adds the ssh name `factory` (the address, user `factory`) to the PC's `~/.ssh/config`.
- After step 5: `ssh root@SERVER timedatectl set-timezone Asia/Jerusalem` (Israel time, else `setup.sh` says MISSING), `ssh factory gh auth setup-git`, `ssh factory gh repo clone <owner/repo> factory/a`, `ssh factory bash factory/a/tools/setup/setup.sh --check`, then `ssh factory bash factory/a/tools/setup/setup.sh --install`.
- After step 6: `ssh factory "chmod 600 ~/.oren/app.pem"`, `scp ~/.oren/backup.pub factory:~/.oren/`, `ssh factory python3 factory/a/tools/setup/server_backup.py`.
- After step 9: `ssh factory bash factory/a/tools/setup/setup.sh --check` (nothing `MISSING`, nothing left that only the owner can do).
- Before step 11: `python tools/move/switch.py to server --check` (`ready; nothing was changed`).
- After step 11 (also after every later run of it): `ssh factory python3 factory/a/tools/setup/server_backup.py` again (only now is the role handoff file there, so only now does the backup list it), then the rest of the list below.

### Still to check
Before the switch (the scripts and their order: docs/setup.md, "A new server: day one"):
- [ ] `server_users.py --check`, `setup.sh --check`, `5605_machines.py --check`, `server_backup.py --check` and `harden.py --check` say nothing is left to do and nothing is MISSING.
- [ ] Claude there has the permission mode and rules, the phone push and the user instructions: on the PC run `python tools/owner_scripts/5514_claude_user.py --check`, then without `--check` (backup there; `--undo` puts it back). Agents do not write these settings.
- [ ] The first-start dialogs are answered there (`setup.sh --check` names each one that is open, with its one step): login and theme, folder trust for `~/factory`, remote control, the warning of the permission mode.
- [ ] Logins and keys put there by hand (the move copies none; `setup.sh --check` names what is missing): `gh`, Claude, the App key, `~/.oren/console.json`, the private names list, the Slack tokens. The backup settings are written by `server_backup.py`.
- [ ] Both clocks are right (a wrong clock makes the board look old or current when it is not).
- [ ] `[machines.<name>] switch = [...]` works from the PC without a password prompt: `switch.py to <name> --check` says `ready`.
- [ ] **Try one owner task by hand on the other machine** and see it report back.
- [ ] The daily backup runs on the other machine before it becomes the only home.
- [ ] The play log's own user: `sudo python3 tools/move/data_user.py` says `nothing to change` and nothing MISSING; the factory user gets `Permission denied` on `ls /home/play-data`; `sudo systemctl start play-data-archive` says `ok` in its journal.
- [ ] Codex, if wanted there: the setup of `codex.md` "On Linux", then `codex_launch.py check` says PASS and `codex_task.py dry` passes.

Right after the switch:
- [ ] Each role (orchestrator, inbox, inspector, executor) runs a command with no prompt: ask it for `git status` and see it answer by itself.
- [ ] One phone push arrives: ask the orchestrator to send one test push, and see it on the phone.
- [ ] The board and the oren-lanes pane on the PC show the other machine; the header age moves.
- [ ] `hc machine ls` on the PC shows the server, and the PC herdr shows its live sessions: type into the inspector and see it answer. (The `hc machine` commands follow herdr 0.1.23's schema and were never tried on a real server: if they differ, fix `tools/move/window.py`.)
- [ ] `hc ls --all --json` on the PC: note whether it lists the server's terminals, and that such a row has a `machine` field (the factory leaves those out by it).
- [ ] After the switch, and again after a restart of the server, the roles and watchdog run without anyone logging in (`loginctl enable-linger` done).
- [ ] `msg.py`: one message role to role on the server; one from a PC session to a server role, and its reply arrives.
- [ ] **Switch the PC off** for an hour: on the server (by phone) the runner still starts work, the timers run and the daily backup runs.
- [ ] The phone app ("The phone" above) opens the inspector while the PC is off.
- [ ] Sounds: let the inspector finish a turn, and once let it wait for a permission; within a few minutes the PC plays the soft chime, then the double beep, each once. Twice = herdr plays them itself now: remove `sound(runs)` from `tools/move/window.py`.
- [ ] Cut the link (turn the network off for a minute): both keep the last data with its age; off for 6 minutes: both show the time of the last data. Turn it on: they recover.
- [ ] Restart the PC: nothing starts there, and within 5 min the board shows the other machine again.
- [ ] Restart the other machine: the factory starts by itself.
- [ ] One issue goes start to merge there (worker, review, merge).
- [ ] One owner question is asked and answered; one `owner_run.py --cmd` action is run there.
- [ ] Phone push and Slack messages arrive.
- [ ] Idle worker windows may stay open on the PC after the move: close them. A freeze the owner set himself is lifted by the move, also by one that fails; `switch.py` says so (`--check` too).
- [ ] **Try the way back:** `switch.py back`, then check the factory runs on the PC and not there. With the other machine unreachable, read what `back` asks before using `--target-is-off`.
