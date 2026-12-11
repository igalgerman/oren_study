# Panel question dialog (#3409, part of #3313)

Written 2026-12-11 (Israel). Code: `tools/herdr/factory-board/board.js` (`dialogOf`, `rowTitle`), `main.js` (the dialog drawing, `openDialog`, `openTile`).
Tests: `tools/herdr/factory-board/test_board.mjs` (names start `3409`).

## What the owner asked
Clicking a question in the panel opens a dialog to answer it there (10 Dec, #3313). Everything visible is Hebrew, right to left.
This reverses the 29 Nov decision that closed #1146 (answer buttons on the panel); the old design (#1121) is not reused (it proved the caller with Telegram, which is gone).

## Step 0 and what was built
Step 0 asks for proof that a command started by the panel has a parent process chain no agent terminal can have. That is a read-only check on the owner's PC. A cloud worker cannot run it,
so by the issue's own rule only the **fallback** is built:
- the dialog SHOWS the card: kind, how long it waits, `N מתוך M`, title, what is asked (details), Recommended, Why, Why it needs you (not approved automatically), What it blocks, the options (the recommended one first), previous / next / close;
- every option button, "Other answer" and "Details" is an https `Link` to the card in the console: `board.json` `owner_qs[].console` = `console_mirror.card_link(base, key)` = `<console address>/console#<key>`, with `owner_qs[].key` beside it (the open-list key, added by `modcache.qs_of`). `board.py` reads only the `url` of the LOCAL `~/.oren/console.json` (the file `console_mirror` reads), never a key, and no address is in the repo. No key, no local address or no Link API: plain text, and the notice line says so. The GitHub comment address (`owner_qs[].url`) is not used by the dialog;
- a question row and the Needs you tile (the first question) open it; the dialog follows the card by its `key`, so a refresh that reorders the list never shows another card; when the card is gone the view drops back to the panel and does not reopen by itself (a card with no key is followed by its place). The open dialog is not saved (not in the herdr UI state);
- the recommended mark is the console's own pattern (`(מומלץ)`, `[מומלץ]`, `מומלץ`, `recommended`, any case), so the card fields match;
- Simplicity: four controls go to the same address. It was kept because the issue's dialog lists them, and the recommended option has no accent colour (it is not an answer). One "open in the console" link is the simpler form the owner can ask for (a new issue);
- missing fields are said in words (`אין סיבה רשומה`, `אין המלצה רשומה`, `לא רשום מה זה חוסם`), never invented (same rule as #3399).

## What is NOT built (waits for step 0 and the security review): follow-up #3611
`qwin.py panel-answer <key> <option>`, the caller-chain check, the `via=panel` bot record, first-answer-wins and the merge-approval head check, the "received" message and the result from the next snapshot.
Those are the answer path; they change what records an owner answer (an owner item: independent Opus security review, then the owner's merge OK). When step 0 passes, the dialog's option click calls the command
instead of opening the console; `dialogOf` already has the option numbers and the card key to pass.

## What protects this path once the watchdog installs the panel view files from main (#3398)
In the fallback, nothing: there is no answer path to protect. The watchdog copies `main.js`, `board.js`, `mod.json` from main into the panel, so a later change to them reaches the panel without the owner looking at it.
Because the view can only open an https link, such a change cannot record an answer. The mod holds no key or token and makes no network call (test `3409: the mod holds no key, token or answer command`).
For the full answer path the protection must NOT be the view files: the check lives in `qwin.py` (the caller chain must be the panel's own window, a made-up chain from an agent terminal, the inspector, a cloud session or an unknown caller is refused),
so a changed view file can only ask, never decide. The security review has to state that again for the real code, and it must say whether the process-chain proof still holds when the installed view is replaced by a file from main.

## Owner notice
Reversible, kid-free choice taken by the agents (Simplicity first): the fallback is built now because the proof step needs the PC. The owner can override it (a new issue).
