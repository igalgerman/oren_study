# PC setup

One command on a new or formatted Windows PC (PowerShell 5.1 or 7, from a checkout):

    powershell -File tools\setup\setup.ps1 -Install

- Checks git, gh, node 22, claude, miniforge python, herdr; `-Install` adds the missing ones via winget.
- Makes the work folder, the `bin\python3` shim and an empty `%USERPROFILE%\.oren`; clones the repos, fixes an old `origin`.
- Starts herdr and the control sessions, installs the tasks `Oren recover` and `Oren beatcheck`, prints OK / FIXED / MISSING per step.
- Safe to run again ("nothing to do"); `-DryRun` only prints the plan (CI runs it with mocks, #868); the repo name comes from `repo` in `tools/runner/config.toml` (or `-Repo owner/name`).
- Stays manual: `gh auth login`, the two herdr spaces (`control_space`, `herdr_space`), secrets (checked by a separate `-Check`), Claude Code settings and plugins.
- `-Check` (#867): lists every secret as present / missing / empty (key names only, never a value); the Hebrew checklist is `docs/setup-secrets.he.md`.

## Linux (#5317)

The launchers have `.sh` twins with the same arguments: `tools/recover.sh`, `tools/orchestrator.sh`, `tools/freeze.sh`, `tools/runner/run.sh`. Machine paths come from `tools/runner/config.local.toml`; the scripts need `python3` 3.11 or newer.

- Start by itself: `tools/recover.sh --install` writes the user timer `factory-recover` (1 minute after the machine starts) in `~/.config/systemd/user`; `python3 tools/runner/beatcheck.py --install` writes `factory-beatcheck` (every 5 minutes; a full recover also installs it).
- Add `--write-only` to write the files without switching them on; run `--install` again to switch on.
- `--remove` (on both) switches the timer off and deletes the files; what is already running goes on. It leaves `loginctl enable-linger` on (it lets the timers run with nobody logged in).
