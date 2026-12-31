# PC setup

One command on a new or formatted Windows PC (PowerShell 5.1 or 7, from a checkout):

    powershell -File tools\setup\setup.ps1 -Install

- Checks git, gh, node 22, claude, miniforge python, herdr; `-Install` adds the missing ones via winget.
- Makes the work folder, the `bin\python3` shim and an empty `%USERPROFILE%\.oren`; clones the repos, fixes an old `origin`.
- Starts herdr and the control sessions, installs the tasks `Oren recover` and `Oren beatcheck`, prints OK / FIXED / MISSING per step.
- Safe to run again ("nothing to do"); `-DryRun` only prints the plan (CI runs it with mocks, #868); the repo name comes from `repo` in `tools/runner/config.toml` (or `-Repo owner/name`).
- Stays manual: `gh auth login`, the two herdr spaces (`control_space`, `herdr_space`), secrets (checked by a separate `-Check`), Claude Code settings and plugins.
- `-Check` (#867): lists every secret as present / missing / empty (key names only, never a value); the Hebrew checklist is `docs/setup-secrets.he.md`.
- Backup of what GitHub does not hold (#5316): `python3 tools/backup/backup.py new-key PRIVATE_KEY | size | make FILE | restore FILE --key PRIVATE_KEY`, one encrypted file. The list (example: `tools/backup/backup.example.toml`) and the public key (`backup.pub`, it only locks) live in the private folder. The private key is the only thing that opens an archive: `new-key` writes it to a path off the machine (a USB stick), and it stays off. Read what `size` lists before the first backup; stop the runner and watchdog before a restore. Daily copy on the owner's Google Drive (#5321, `tools/backup/drive.py`): `connect` once (the owner to-do card says how), then the watchdog uploads a checked copy every day, keeps the copies of the last 14 days and alarms after 26 h without it; a copy with over 30 % fewer files or bytes than the last one removes no old copy and alarms (#5697). Such a held copy is not taken by a restore: once its smaller size is explained, `drive.py accept --copy NAME` makes the newest one count as good; when the copy a restore takes is over 2 days old, an alarm says so (#6460). `backup.py size --counts` shows only numbers per entry and per reason left out. On a fresh machine `drive.py restore --key PRIVATE_KEY --to DIR` signs in, fetches and restores it (same OAuth client); On the PC, `python tools/backup/drive.py test-restore --key KEY_FILE --from factory` fetches the sealed copy via SSH and checks its recorded totals in memory.

Two things about that backup (#5260): `private_names.txt` and the play log are never in it, so `docs/setup-secrets.he.md` means another copy of them, the owner's own. When the newest copy on Drive is much smaller than the last full one, `drive.py restore` takes the last full one and names the small one it skipped; `--copy NAME` takes another.

## Linux (#5317)

The launchers have `.sh` twins with the same arguments: `tools/recover.sh`, `tools/orchestrator.sh`, `tools/freeze.sh`, `tools/runner/run.sh`. Machine paths come from `tools/runner/config.local.toml`. The scripts need `python3` 3.12 or newer.

- Start by itself: `tools/recover.sh --install` writes the user timer `factory-recover` (1 minute after the machine starts) in `~/.config/systemd/user`; `python3 tools/runner/beatcheck.py --install` writes `factory-beatcheck` (every 5 minutes; a full recover also installs it).
- Add `--write-only` to write the files without switching them on; run `--install` again to switch on.
- The units' PATH is the installing shell's, with the user's `~/.local/bin` (and `~/bin`) in front and the folder of `hc` at the end, so a short ssh PATH works (#5515).
- `--remove` (on both) switches the timer off and deletes the files; what is already running goes on. It leaves `loginctl enable-linger` on (it lets the timers run with nobody logged in).

## A new server: day one (#5605)

The owner's own commands, in order, with what a good result looks like: `docs/agents/two-machines.md`, "First day". Below: what each script does.

In this order. Every script has `--check` (dry run, changes nothing) and can be run again. `SERVER` is the server's address; `factory` is the ssh name the PC uses for its factory user (`~/.ssh/config`).

| # | Where | Command | What it does |
|---|---|---|---|
| 1 | PC, then root on the server | `scp tools/setup/server_users.py root@SERVER:server_users.py`, then `ssh root@SERVER python3 server_users.py` | the users `factory` (with root's SSH keys) and `codex`, and the base programs (git, gh, node 22, python, openssl, cron) |
| 2 | server, as `factory` | `gh auth login`, `gh repo clone <owner/repo> ~/factory/a`, `bash ~/factory/a/tools/setup/setup.sh --install` | the rest of the machine (next section); it names every login and file that is still missing. herdr core is installed by hand |
| 3 | PC, main checkout | `python tools/owner_scripts/5605_machines.py` | `[machines.server]` and `this_machine` in `config.local.toml` on both sides, backed up first; nothing changes if either side looks wrong |
| 4 | PC, main checkout | `python tools/owner_scripts/5514_claude_user.py` | Claude's permission mode and rules, phone push and user instructions, to the server |
| 5 | server, as `factory`, in `~/factory/a` | `python3 tools/setup/server_backup.py` | `~/.oren/backup.toml` with the server's paths; names `backup.pub` if it must be copied over. Run again after the move (it then lists the role handoff) |
| 6 | server, as root | `python3 -B ~factory/factory/a/tools/move/harden.py --user factory` | SSH by key only, firewall, security updates, the login alarm. The alarm goes to the owner's phone from the server itself, so it works with the PC off; a missing step is printed as MISSING |

The Codex work folder, sudo rule and settings are the owner's Codex setup (docs/agents/codex.md, "On Linux").

## New Linux factory machine (#5320)

From a checkout:

    bash tools/setup/setup.sh --check     # dry run: changes nothing
    bash tools/setup/setup.sh --install   # also installs what apt / npm can give (Claude Code into the user's ~/.local, no root)

- Checks git, gh, node 22, python 3.12 + psutil, openssl, claude and herdr core (`hc`); `node` comes from `server_users.py` (day one, step 1), elsewhere by hand; `hc` is installed by hand.
- Reviews on API credit: checks `claude-agent-sdk` (`--install` adds it with pip, for this user); the key file is named with the other private files. `agy` (Antigravity CLI): its version and `agy login --status`, asked as its own user, once it is set up (`docs/agents/antigravity.md`); before that a `SKIP` line. `opencode` has no launcher yet: a `SKIP` line says whether the program is there.
- Makes `~/factory` (with `bin`, `shots`, `reports`) and `~/.oren/`, clones the checkout to `~/factory/a` (the game and data repos next to it) with the git e-mail and, when the machine has none, a git user name, and writes its `tools/runner/config.local.toml` once (never overwritten). The owner's override keys are in it, commented out.
- Writes `~/.claude/settings.json` (the plugins, no key) when there is none.
- Names as MISSING until present (names only, no private text): the permission mode and rules, the phone-push setting, the user-level `CLAUDE.md` and the first-start dialogs (login, folder trust, remote control). The owner brings the first three over with `python3 tools/owner_scripts/5514_claude_user.py` on the old machine (backup, `--check`, `--undo`); `switch.py to NAME --check` names the same points.
- Writes the autostart timers (`factory-recover`, `factory-beatcheck`) but does not switch them on: the first move here does, or `tools/recover.sh --install`.
- Names every private file that a tool may need and is missing or empty (names only). Play-log files are not asked for: the factory never holds them. On a server they belong to their own user, set up by `tools/move/data_user.py` (docs/agents/two-machines.md, #5516).
- Prints OK / FIXED / MISSING per step and ends with what only the owner can do (logins, key files). Starts no factory process and switches on no service.

## Move the factory to another machine, and back (#5326)

Run `to` from a plain terminal on the machine that runs the factory now, and `back` from the machine it left. The machines are the `[machines.<name>]` list of the settings; each needs its `switch` line (example in `tools/runner/config.toml`).

    python3 tools/move/switch.py to NAME --check   # every step and what is missing; changes nothing
    python3 tools/move/switch.py to NAME           # wait for running work, stop here, copy, start there
    python3 tools/move/switch.py back              # the same the other way; also has --check

- It waits up to 3 hours for running work to end (`--wait-min`). If a step fails, the factory runs again where it was.
- While the factory is away, nothing starts it here, also after a restart (the mark `tools/runner/.runs/moved_away.json`).
- If the other machine does not answer, `back` starts nothing. Switch that machine off first, then `back --target-is-off`: work goes on with the state from before the move, and that machine must stay off.
- Not copied, and said by the move and its `--check`: a `[role_routing]` of the machine's own `config.local.toml`. Not copied either: the owner's `/etc/factory-routing.toml` (#6177); the owner sets it there with `6177_role_switch.py`.
- Copied: the allow list in `tools/move/switch.py`, and from outside the checkout: private role notes and reports under `~/.oren/`, Claude memory of the work folder, the work folder's `*.md` notes and the reports folder. These are only added to: a newer file replaces an older one, nothing is deleted. Play data, secrets, keys and transcripts stay, and so do uncommitted changes in work folders. What a copy replaced is kept once, in `.runs/before_move`.
- While it is away, the PC's board and lanes pane show the other machine. What stays on the PC, what does not work yet and the first-day checklist: `docs/agents/two-machines.md`.

## Split the factory over machines (#5323)

The role groups are the control block (the four roles, runner, merges, watchdog), the owner-task workers and Codex. Each has one machine; only that one starts, restarts and merges its work.

1. Stop the group's work on the machine that has it.
2. In `config.local.toml` of every machine, the same names under `[groups]` (all three; see `tools/runner/config.toml`), and each machine's own `this_machine`. From here on nobody starts the group.
3. On the new holder: `python3 tools/runner/placement.py record` writes the shared record (branch `factory-placement`: group and machine names only).
4. `python3 tools/runner/placement.py` on each machine shows what it holds, and why not.

- If the record cannot be read or is not the same as the settings, the machine starts and merges nothing for that group and raises one alarm. A failed or skipped GitHub read alarms only after 15 min with no good read (#6665), and it needs no settings change.
- A lanes poller that runs when the control block moves takes no new pick there; it ends after its running lanes (#6061). The board shows Codex as held by another machine.
- Also with the three names empty: a machine whose names are empty starts nothing while the record names a holder.
- Single owner-task workers on another machine, without a split: `docs/agents/two-machines.md`, "Workers on another machine".
- `switch.py` moves a factory that is not split. Back to not split:
  1. On every machine but the one that keeps the factory: `python3 tools/runner/runner.py --freeze`, and close its owner-task tabs. The record no longer keeps them off after step 3.
  2. Empty the three names in `config.local.toml` of every machine.
  3. On the one that keeps it: `python3 tools/runner/placement.py clear`.
