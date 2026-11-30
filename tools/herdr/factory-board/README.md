# factory board (#1119)

Read-only herdr mod, "Calm rows" (#1233): a 320 px dock block, top to bottom: header with a `⋯` sections menu; one headline sentence (`Nothing needs you` / `N questions wait for you`)
with an `Answer` button (opens the question link in the browser, the only action); a health line (5h bar and %, week %, `! N alarms` in red only when > 0, `main CI pass|fail|?`);
one project row per project the data gives (state pill, counts line); five folded one-line sections with the key number in the line (Needs you, Agents, Work, Usage, Today;
Agents open by default); a data-age footer. Open / hidden sections are remembered with herdr's `setShared` (UI state, not a file write).
Reads local runner files only (`gh_cache.json`, `lanes.json`, `queue.json`, `usage.json`, `usage_alarms.json`, `inspector_mod.json`, `main_ci.json`, `stats.jsonl`, `projects.toml`) and herdr's live `agents()`; zero network or GitHub calls.
A missing source or one older than 10 min shows `?` in the unknown colour, never green or red; a board older than 10 min shows only `? Board data is old` and an amber footer (no old numbers).
Usage is never red (#1116). `main_ci`: `SUCCESS` pass, `FAILURE`/`ERROR` fail, the rest unknown (#1327). `lanes`: no lanes file = 0 running (a real value), stale or unreadable = unknown.
Nothing writes or answers anything. Real names appear only at runtime from the local files; the tests use made-up data.

Files: `board.py` (writer -> `board.json`), `board.js` (pure `layout(board, now, agents, ui)`: the blocks as data, text + tone), `main.js` (the herdr-app view: tones -> theme tokens, drawing, clicks), `mod.json`, `dock.py`, `install.sh`.
`owner_qs` (first 5 open questions: text, window, link) rides in `.runs/inspector_mod.json` as `qs` (watchdog `inspector_mod_tick` -> `modcache.write`).
`main.js` styles with `S(el, [method, ...args])`, which skips a method the herdr-app API does not have, so a missing style call makes the panel plainer instead of blank. Check on the PC after install: `herdr-app check`, then `herdr-app shot` (never commit the shot).

- Install (ONE command): `sh tools/herdr/factory-board/install.sh`  (folder: `HERDR_APP_HOME`, default `~/.config/herdr-app`, mod at `mods/factory-board`). herdr-app layout (#1233): `mod.json` + `main.js` (a `View` class) + `board.js`; the absolute `board.json` path (`C:/...` form where `cygpath` exists) is written into `main.js`. It also deletes the stale hooks-format copy in `~/.config/herdr/mods`. Check: `herdr-app check ~/.config/herdr-app/mods/factory-board`, then `herdr-app shot` (do not commit the shot: it shows terminals).
- Docking (#1233): `mod.json` has `"place": "none"` and no palette entry (`mod.open` only makes a popup). herdr-app shows a mod only where a layout puts it and the shipped `main` layout is read-only, so `install.sh` clones `main` into the personal layout `factory` (`herdr-app do layout.clone`, once; `LAYOUT_NAME` / `LAYOUT_BASE` override) and `dock.py` adds ONE `factory-board` block (320 px) next to `main` in its `work-body` row, so the board is always visible with no command. Idempotent; a shipped layout file is never edited. Trade-offs: the clone stops getting app updates to `main`; the board shows only in the layout that has the block (`ctrl-shift-l` cycles layouts, `ctrl-alt-shift-escape` returns to `main`). `remove` deletes the mod folder and the block, and leaves the personal layout.
- Remove: `sh tools/herdr/factory-board/install.sh remove`
- Writer: the watchdog (`board_tick`, every minute) writes `.runs/board.json` with `board.write()`, like `inspector_mod.json` (#948); nothing else to start. One-off: `python3 board.py [runs folder] [out]`.
- The project pill is `stuck` (red) only when PRs the runner could merge (`review`, `ci`, `merging`) wait and no merge for 20 min; draft, blocked, ci-red, conflict and owner-merge PRs do not count.
- Tests (CI `tools` job): `node tools/herdr/factory-board/test_board.mjs` and `python3 tools/herdr/factory-board/test_board.py`.
