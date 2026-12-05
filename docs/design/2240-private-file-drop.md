# #2240 Private file drop (Factory -> Dot)

Goal: the Factory hands a finished private document to the Dot, owner-only, nothing on Slack or GitHub, no owner relay.

## Options compared

| | A. Bot file upload in a private Slack channel | B. Private page on the worker behind the Dot read key (chosen) |
|---|---|---|
| Privacy | The file lives in Slack's storage (workspace admins, exports, search index, retention rules). Slack is a channel the rules say must not carry private documents. | Lives in the owner's own D1 table; only two secrets open it; no list route; never linked; `no-store`; text never logged (audit row = method + route). |
| Scope / limits | New bot scope `files:write` + `files:read` and the Dot reading Slack files; file type and size limits are Slack's. | One route `/api/drop/<name>`, text, max 200 KB, one document per name, 7 days. Reuses the Dot's existing read key (#2091). |
| Owner setup | Add scopes to the Slack app, reinstall, re-link the bridge (several clicks, a token change). | One script: `tools/owner_scripts/2240_drop_write_key.py` (makes the Factory's write key; needs `DOT_READ_KEY` from #2091). |
| Undo | Remove scopes, delete files by hand in Slack. | `--revoke` deletes the secret (nobody can write); documents expire alone after 7 days; `dot_drop.py delete <name>`. |
| Risk | Widens the Slack app's power for everything. | Small: separate write key, Dot key stays read-only (refused 403 on write/delete). |

Choice: B. It adds no new third party, no new scope, and one owner script.

## How it works
- Factory: `python3 tools/runner/dot_drop.py put <name> <file>` (needs `DROP_WRITE_KEY` in its environment; `delete <name>` is the undo). It prints one line, never the text.
- Dot: `GET https://oren-game.pages.dev/api/drop/<name>` with `Authorization: Bearer <DOT_READ_KEY>` (or `x-dot-key`). 404 when missing or older than 7 days.
- Keys are separate: the write key cannot read, the Dot key cannot write, delete or list, the parent/read-token keys do not open it, a key in the URL is refused.
- Name: `a-z 0-9 _ -`, up to 40; the name is in the audit row, so use neutral names (`report-1`, never content).

## Owner steps (before any real document)
1. Make sure `DOT_READ_KEY` exists (#2091).
2. Run `python3 tools/owner_scripts/2240_drop_write_key.py --check`, then without `--check`; put the printed key in the Factory's environment as `DROP_WRITE_KEY`.
3. Approve the route (the owner gate); only then does a real document go through. Tests use synthetic text only.

## Proof
`oren2/tests/drop.test.js` (worker + fake D1), `tools/runner/test_dot_drop.py` (client round trip), `tools/test_owner_script_2240.py` (script).
