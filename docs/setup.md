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
- `--remove` (on both) switches the timer off and deletes the files; what is already running goes on. It leaves `loginctl enable-linger` on (it lets the timers run with nobody logged in).

## New Linux factory machine (#5320)

From a checkout:

    bash tools/setup/setup.sh --check     # dry run: changes nothing
    bash tools/setup/setup.sh --install   # also installs what apt / npm can give

- Checks git, gh, node 22, python 3.12 + psutil, openssl, claude and herdr core (`hc`); `node` and `hc` are installed by hand.
- Makes `~/factory` (with `bin`, `shots`, `reports`) and `~/.oren/`, clones the checkout to `~/factory/a` and writes its `tools/runner/config.local.toml` once (never overwritten).
- Prints OK / FIXED / MISSING per step and ends with what only the owner can do (logins, key files). Starts no factory process and no service.

## Move the factory to another machine, and back (#5326)

Run it from a plain terminal on the machine that runs the factory now. The machines are the `[machines.<name>]` list of the settings; each needs its `switch` line (example in `tools/runner/config.toml`).

    python3 tools/move/switch.py to NAME --check   # every step and what is missing; changes nothing
    python3 tools/move/switch.py to NAME           # wait for running work, stop here, copy, start there
    python3 tools/move/switch.py back              # the same the other way; also has --check

- It waits up to 3 hours for running work to end (`--wait-min`). If a step fails, the factory runs again where it was.
- While the factory is away, nothing starts it here, also after a restart (the mark `tools/runner/.runs/moved_away.json`).
- If the other machine does not answer, `back` starts nothing. Switch that machine off first, then `back --target-is-off`: work goes on with the state from before the move, and that machine must stay off.
- Copied: the allow list in `tools/move/switch.py`. Play data, secrets and transcripts stay, and so do uncommitted changes in work folders and private role notes. What a copy replaced is kept once, in `.runs/before_move`.
- While it is away, the PC's board and lanes pane show the other machine. What stays on the PC, what does not work yet and the first-day checklist: `docs/agents/two-machines.md`.

## Split the factory over machines (#5323)

The role groups are the control block (the four roles, runner, merges, watchdog), the owner-task workers and Codex. Each has one machine; only that one starts, restarts and merges its work.

1. Stop the group's work on the machine that has it.
2. In `config.local.toml` of every machine, the same names under `[groups]` (all three; see `tools/runner/config.toml`), and each machine's own `this_machine`. From here on nobody starts the group.
3. On the new holder: `python3 tools/runner/placement.py record` writes the shared record (branch `factory-placement`: group and machine names only).
4. `python3 tools/runner/placement.py` on each machine shows what it holds, and why not.

- If the record cannot be read or is not the same as the settings, the machine starts and merges nothing for that group and raises one alarm.
- `switch.py` moves a factory that is not split: empty the three names first.
