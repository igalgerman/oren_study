# PC setup

One command on a new or formatted Windows PC (PowerShell 5.1 or 7, from a checkout):

    powershell -File tools\setup\setup.ps1 -Install

- Checks git, gh, node 22, claude, miniforge python, herdr; `-Install` adds the missing ones via winget.
- Makes the work folder, the `bin\python3` shim and an empty `%USERPROFILE%\.oren`; clones the repos, fixes an old `origin`.
- Starts herdr and the control sessions, installs the tasks `Oren recover` and `Oren beatcheck`, prints OK / FIXED / MISSING per step.
- Safe to run again ("nothing to do"); `-DryRun` only prints the plan (CI runs it with mocks, #868); the repo name comes from `repo` in `tools/runner/config.toml` (or `-Repo owner/name`).
- Stays manual: `gh auth login`, the two herdr spaces (`control_space`, `herdr_space`), secrets (checked by a separate `-Check`), Claude Code settings and plugins.
- `-Check` (#867): lists every secret as present / missing / empty (key names only, never a value); the Hebrew checklist is `docs/setup-secrets.he.md`.

## New Linux factory machine (#5320)

From a checkout:

    bash tools/setup/setup.sh --check     # dry run: changes nothing
    bash tools/setup/setup.sh --install   # also installs what apt / npm can give

- Checks git, gh, node 22, python 3.12 + psutil, openssl, claude and herdr core (`hc`); `node` and `hc` are installed by hand.
- Makes `~/factory` (with `bin`, `shots`, `reports`) and `~/.oren/`, clones the checkout to `~/factory/a` and writes its `tools/runner/config.local.toml` once (never overwritten).
- Prints OK / FIXED / MISSING per step and ends with what only the owner can do (logins, key files). Starts no factory process and no service.
