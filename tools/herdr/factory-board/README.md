# factory board (#1119)

Read-only herdr mod, "Calm rows": moving line (last merge; red over 20 min with PRs waiting), lanes, one word per open PR for why it waits,
queue, owner questions, main CI, GitHub budget, one usage line (never red, #1116), one today-vs-before sentence.
Reads local runner files only (`gh_cache.json`, `lanes.json`, `governor.json`, `usage.json`, `inspector_mod.json`, `main_ci.json`); zero network or GitHub calls.
A missing source or one older than 10 min shows `? unknown`, never red or green (main CI stays unknown until a `main_ci.json` `{at, state: pass|fail}` is written).
No button writes or answers anything. Real names appear only at runtime from the local files.

- Install (ONE command): `sh tools/herdr/factory-board/install.sh`  (folder: `HERDR_APP_HOME`, default `~/.config/herdr-app`, mod at `mods/factory-board`). herdr-app layout (#1233): `mod.json` + `main.js` (a `View` class) + `board.js`; the absolute `board.json` path (`C:/...` form where `cygpath` exists) is written into `main.js`. It also deletes the stale hooks-format copy in `~/.config/herdr/mods`. Check: `herdr-app check ~/.config/herdr-app/mods/factory-board`, then `herdr-app shot` (do not commit the shot: it shows terminals).
- Docking (#1233): `mod.json` has `"place": "none"` and no palette entry (`mod.open` only makes a popup). herdr-app shows a mod only where a layout puts it and the shipped `main` layout is read-only, so `install.sh` clones `main` into the personal layout `factory` (`herdr-app do layout.clone`, once; `LAYOUT_NAME` / `LAYOUT_BASE` override) and `dock.py` adds ONE `factory-board` block (320 px) next to `main` in its `work-body` row, so the board is always visible with no command. Idempotent; a shipped layout file is never edited. Trade-offs: the clone stops getting app updates to `main`; the board shows only in the layout that has the block (`ctrl-shift-l` cycles layouts, `ctrl-alt-shift-escape` returns to `main`). `remove` deletes the mod folder and the block, and leaves the personal layout.
- Remove: `sh tools/herdr/factory-board/install.sh remove`
- Writer: the watchdog (`board_tick`, every minute) writes `.runs/board.json` with `board.write()`, like `inspector_mod.json` (#948); nothing else to start. One-off: `python3 board.py [runs folder] [out]`.
- The moving line is red only when PRs the runner could merge (`review`, `ci`, `merging`) wait; draft, blocked, ci-red, conflict and owner-merge PRs do not count.
- Tests (CI `tools` job): `node tools/herdr/factory-board/test_board.mjs` and `python3 tools/herdr/factory-board/test_board.py`.
