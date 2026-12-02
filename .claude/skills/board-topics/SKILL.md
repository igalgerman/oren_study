---
name: board-topics
description: Customize the factory board (the herdr dock). Add, change, remove or reorder a topic (a row with a short status and a link) from a plain request, and feed a topic's status. Use when the owner says "add X to the board", "remove Y from the board", "put Z first", or "the board shows nothing for W".
---

# Board topics (#1362)

A topic is ONE row in the board's `Topics` fold: a title, a status in words, a link. Topics live in one small config, never in board code. Keep the board minimal: add a topic only when the owner asked for it.

## Where the config lives

- `tools/herdr/factory-board/topics.json` is the public list (synthetic ids only: `game`, `factory`, `console`). Edit it for a topic that every checkout should have.
- `~/.oren/board_topics.json` (env `OREN_BOARD_TOPICS_LOCAL`) is the LOCAL list, never committed, same shape. The owner's other project folders, their names and paths go ONLY here, never into this repo, an issue or a PR. The agents never run commands that change those folders (the watcher only reads).

Shape (both files): `{"stale_min": 15, "topics": [{"id": "x", "title": "Short title", "source": "...", "url": "https://..."}]}`.
`id` is lower case letters, digits and `-`. `url` is optional and must be https. `stale_min` per topic is optional (default 15).

## Add a topic

Pick the source, add one entry, then check with `python3 tools/herdr/factory-board/board_topics.py list` (it prints the rows exactly as the board builds them, from the registry, the gh cache and the feeds):

- `"source": "project:<registry name>"` shows the open PR and issue counts of a project in `projects.toml`, and goes red when merging is stuck. It never pushes the owner: a stalled merge is the orchestrator's job and the #891 progress alarm already tells him. The 'stuck' colour shows on the registry default project (Factory) even when the waiting PR is a game one: game and infra share one repo.
- `"source": "push"` is fed by the agent or script that owns the topic: `python3 tools/herdr/factory-board/board_topics.py push <id> "short status" --tone ok|warn|bad|plain [--url https://...] [--owner]`. `--owner` means the owner must know: he is told once per change, without asking. A script that owns a topic calls this on every run.
- `"source": "folder", "path": "<local folder>"` is for another project folder on the PC. The watcher (a plain script, no model, run by the watchdog every minute and at most every 5 min per folder) reads `git status` and the last commit, READ ONLY, and pushes the result. Put these only in the local file.

## Change a topic

Edit its title, url or `stale_min` in the file that holds it. To change a shipped topic on this PC only, put an entry with the same `id` in the local file: it replaces the shipped one.

## Remove a topic

Delete its entry, or hide a shipped one on this PC only with `{"id": "x", "remove": true}` in the local file.

## Reorder

The board shows topics in file order: shipped topics first, then local ones. Move the entry, or hide a shipped one and re-add it in the local file to put it last.

## What the board shows

A status in words and the link. A topic with no data says why (`no status pushed yet`, `folder not found on this PC`, `no GitHub data: the cache is old`), never a bare `?`. A feed that stops arriving shows `stale: no update for N min (last: ...)` in the unknown colour; that is a signal to look at whatever should push it.

## Rules

- No play data, no kid's name and no private folder names in any committed file or GitHub text. Tests use synthetic topics.
- The board is read only: a topic never writes to a project, and the watcher never runs anything but `git status` and `git log`.
- After a change run `python3 tools/herdr/factory-board/test_board.py` and `node tools/herdr/factory-board/test_board.mjs`.
