# sw-factory board (#1119)

Read-only herdr mod, "Calm rows": moving line (last merge; red over 20 min with PRs waiting), lanes, one word per open PR for why it waits,
queue, owner questions, main CI, GitHub budget, one usage line (never red, #1116), one today-vs-before sentence.
Reads local runner files only (`gh_cache.json`, `lanes.json`, `governor.json`, `usage.json`, `inspector_mod.json`, `main_ci.json`); zero network or GitHub calls.
A missing source or one older than 10 min shows `? unknown`, never red or green (main CI stays unknown until a `main_ci.json` `{at, state: pass|fail}` is written).
No button writes or answers anything. Real names appear only at runtime from the local files.

- Install (owner, ONE command): `sh tools/herdr/sw-factory-board/install.sh`  (folder: `HERDR_MODS`, default `~/.config/herdr/mods`). It copies `hooks/` (`hooks.json` + `register.js`, same layout as `tools/mods/oren-model`) and writes the absolute `.runs/board.json` path into `register.js`.
- Remove: `sh tools/herdr/sw-factory-board/install.sh remove`
- Writer: the watchdog (`board_tick`, every minute) writes `.runs/board.json` with `board.write()`, like `inspector_mod.json` (#948); nothing else to start. One-off: `python3 board.py [runs folder] [out]`.
- The moving line is red only when PRs the runner could merge (`review`, `ci`, `merging`) wait; draft, blocked, ci-red, conflict and owner-merge PRs do not count.
- Tests (CI `tools` job): `node tools/herdr/sw-factory-board/test_board.mjs` and `python3 tools/herdr/sw-factory-board/test_board.py`.
