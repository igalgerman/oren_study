# PC setup

One command on a new or formatted Windows PC (PowerShell 5.1 or 7, from a checkout):

    powershell -File tools\setup\setup.ps1 -Install

- Checks git, gh, node 22, claude, miniforge python, herdr; `-Install` adds the missing ones via winget.
- Makes the work folder, the `bin\python3` shim and an empty `%USERPROFILE%\.oren`; clones the repos, fixes an old `origin`.
- Starts herdr and the control sessions, installs the tasks `Oren recover` and `Oren beatcheck`, prints OK / FIXED / MISSING per step.
- Safe to run again ("nothing to do"); `-DryRun` only prints the plan (CI runs it with mocks, #868); the repo name comes from `repo` in `tools/runner/config.toml` (or `-Repo owner/name`).
- Stays manual: `gh auth login`, the two herdr spaces (`control_space`, `herdr_space`), secrets (checked by a separate `-Check`), Claude Code settings and plugins.
- `-Check` (#867): lists every secret as present / missing / empty (key names only, never a value); the Hebrew checklist is `docs/setup-secrets.he.md`.
- Backup of what GitHub does not hold (#5316): `python3 tools/backup/backup.py new-key PRIVATE_KEY | size | make FILE | restore FILE --key PRIVATE_KEY`, one encrypted file. The list (example: `tools/backup/backup.example.toml`) and the public key (`backup.pub`, it only locks) live in the private folder. The private key is the only thing that opens an archive: `new-key` writes it to a path off the machine (a USB stick), and it stays off. Read what `size` lists before the first backup; stop the runner and watchdog before a restore. Daily copy on the owner's Google Drive (#5321, `tools/backup/drive.py`): `connect` once (the owner to-do card says how), then the watchdog uploads a checked copy every day, keeps the newest one and alarms after 26 h without it. On a fresh machine `drive.py restore --key PRIVATE_KEY --to DIR` signs in, fetches and restores it (same OAuth client); `drive.py test-restore --key PRIVATE_KEY` proves it restores.

## Linux (#5317)

The launchers have `.sh` twins with the same arguments: `tools/recover.sh`, `tools/orchestrator.sh`, `tools/freeze.sh`, `tools/runner/run.sh`. Machine paths come from `tools/runner/config.local.toml`; the scripts need `python3` 3.11 or newer.

- Start by itself: `tools/recover.sh --install` writes the user timer `factory-recover` (1 minute after the machine starts) in `~/.config/systemd/user`; `python3 tools/runner/beatcheck.py --install` writes `factory-beatcheck` (every 5 minutes; a full recover also installs it).
- Add `--write-only` to write the files without switching them on; run `--install` again to switch on.
- The units' PATH is the installing shell's, with the user's `~/.local/bin` (and `~/bin`) in front and the folder of `hc` at the end, so a short ssh PATH works (#5515).
- `--remove` (on both) switches the timer off and deletes the files; what is already running goes on. It leaves `loginctl enable-linger` on (it lets the timers run with nobody logged in).

## New Linux factory machine (#5320)

From a checkout:

    bash tools/setup/setup.sh --check     # dry run: changes nothing
    bash tools/setup/setup.sh --install   # also installs what apt / npm can give (Claude Code into the user's ~/.local, no root)

- Checks git, gh, node 22, python 3.12 + psutil, openssl, claude and herdr core (`hc`); `node` and `hc` are installed by hand.
- Reviews on API credit: checks `claude-agent-sdk` (`--install` adds it with pip, for this user); the key file is named with the other private files. `agy` and `opencode` have no launcher yet: a `SKIP` line says whether the program is there.
- Makes `~/factory` (with `bin`, `shots`, `reports`) and `~/.oren/`, clones the checkout to `~/factory/a` (the game and data repos next to it) with the git e-mail and, when the machine has none, a git user name, and writes its `tools/runner/config.local.toml` once (never overwritten). The owner's override keys are in it, commented out.
- Writes `~/.claude/settings.json` (the plugins, no key) when there is none.
- Names as MISSING until present (names only, no private text): the permission mode and rules, the phone-push setting, the user-level `CLAUDE.md` and the first-start dialogs (login, folder trust, remote control). The owner brings the first three over with `python3 tools/owner_scripts/5514_claude_user.py` on the old machine (backup, `--check`, `--undo`); `switch.py to NAME --check` names the same points.
- Writes the autostart timers (`factory-recover`, `factory-beatcheck`) but does not switch them on: the first move here does, or `tools/recover.sh --install`.
- Names every private file that a tool may need and is missing or empty (names only). Play-log files are not asked for: the factory never holds them. On a server they belong to their own user, set up by `tools/move/data_user.py` (docs/agents/two-machines.md, #5516).
- Prints OK / FIXED / MISSING per step and ends with what only the owner can do (logins, key files). Starts no factory process and switches on no service.

## Move the factory to another machine, and back (#5326)

Run it from a plain terminal on the machine that runs the factory now. The machines are the `[machines.<name>]` list of the settings; each needs its `switch` line (example in `tools/runner/config.toml`).

    python3 tools/move/switch.py to NAME --check   # every step and what is missing; changes nothing
    python3 tools/move/switch.py to NAME           # wait for running work, stop here, copy, start there
    python3 tools/move/switch.py back              # the same the other way; also has --check

- It waits up to 3 hours for running work to end (`--wait-min`). If a step fails, the factory runs again where it was.
- While the factory is away, nothing starts it here, also after a restart (the mark `tools/runner/.runs/moved_away.json`).
- If the other machine does not answer, `back` starts nothing. Switch that machine off first, then `back --target-is-off`: work goes on with the state from before the move, and that machine must stay off.
- Copied: the allow list in `tools/move/switch.py`, and from outside the checkout: private role notes and reports under `~/.oren/`, Claude memory of the work folder, the work folder's `*.md` notes and the reports folder. These are only added to: a newer file replaces an older one, nothing is deleted. Play data, secrets, keys and transcripts stay, and so do uncommitted changes in work folders. What a copy replaced is kept once, in `.runs/before_move`.
- While it is away, the PC's board and lanes pane show the other machine. What stays on the PC, what does not work yet and the first-day checklist: `docs/agents/two-machines.md`.
