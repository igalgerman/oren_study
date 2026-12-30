# Roy reads the factory himself: the read-only factory API (#3445)

Roy used to ask the inspector for status that the console and the journal already hold. He now reads it directly. **One route, one GET, read only.**

## How Roy reads it (Roy: start here)
- URL: `https://sw-factory.pages.dev/api/console/factory` (the console's own site, #3730)
- Header: `x-console-key: <the factory key>` (header only; a key in the URL is refused). The key is `FACTORY_READ_KEY`. The owner makes it with ONE ready script (`tools/owner_scripts/3445_factory_read_key.py`, to-do item in the owner list): it replaces the key on the console's site, deploys the console (`console-deploy.yml`), checks it live and shows it once, on the owner's terminal. It goes into Roy's own tool settings. Never into Slack or GitHub. On the owner's PC it is also kept in `console.json` (`factory_key`) and in the backups of that file that the script makes in the private folder (the backup before a `--revoke` holds the key being revoked).
- A harmless sample (the `workers` part only):
  ```
  curl -s -H "x-console-key: $FACTORY_READ_KEY" https://sw-factory.pages.dev/api/console/factory | jq '.workers'
  ```
- Filters for the events (all optional, any combination): `?hours=` (1 to 48, default 48), `?source=` (e.g. `runner`, `sos`), `?severity=` (`debug|info|warn|error|critical`), `?issue=` (an issue number). A bad value is 400.
- Poll at most once a minute: the factory pushes new data about once a minute (the answer says when: `pushed_at`), and the server answers from a 60 s copy (header `x-factory-cache: hit`; the filters run on that copy, so changing them does not cost a new read). The console site has its own database (#3730); a faster poll gains nothing.

## What the answer holds
| Part | What |
|---|---|
| `state`, `pushed_at` | `ok` / `stale` (the push is over 15 min old) / `unknown` (nothing pushed yet), and when each source was pushed. An unknown part is `null`, never 0 |
| `workers` | `working`, `allowed`, `requested`, `cap`, `actual`, and `running`: each worker's issue, title, lane (`core`/`pack`/`review`), step and PR |
| `queue` | `startable`, `blocked` (each with its blocker in words), `waits_for_you`, `manual` (parked on purpose: later, manual, part of a batch), the five-part `parts` with reasons, the counts |
| `review_route` | each worker issue with its step (running, review, CI, merging, ...) and PR |
| `events` | the newest 200 events of the last 48 h, newest first, filtered as above (#4264: read from the console diary (table `event_packs`, one row per push (#6167); the older one-per-event table `events` until it is 14 days old), the same events as the console's journal tab, not from the small snapshot). Next to them come the warn / error / critical events and every `incident_*` event of the whole 48 h (at most 120 more), so the list holds up to 320 rows. When the table holds more than 200 in the 48 h, `routine_from` says from when the routine list starts (older routine events are not here; `null` = nothing was cut); when it also holds more than 120 warn+ / incident events, `problems_from` says from when those start (`null` = none was cut); use the filters (`severity=warn` finds failures such as `work_failed`, `issue=`), and the console's diary for the rest. `incidents_open` |
| `questions` | the newest 50 owner questions, pending first, as metadata only: key, issue, gates, `pending` / `answered` / `closed`, who answered (`via`), the exact PR and head of a merge card, and `card`, the link to the card (it opens only with the owner's own sign-in) |
| `todos` | the owner to-do list (open ones and those done in the last 24 h, at most 50): key, kind, issue, title, `open` / `done`, times |
| `health`, `tiles`, `deploy`, `governor` | the system health word and red checks, the six tiles with their why and source time, the last deploy, the governor line |

Out of scope: a forecast or ETA view.

## What it never does and never shows
- Read only: every other method (POST, PUT, PATCH, DELETE, OPTIONS) is 405. The key opens no write, answer, approve, merge or command route (each is 403), and no other read route either.
- An owner approval counts only from the owner's own answer record; Roy's key cannot make one, and nothing in this answer is one.
- No personal or game data: no question text, options or answer, no merge detail, no to-do steps, no saves, no play log, no names. Tests: `tools/console/tests/api.test.js` ('factory api #3445'), `tools/runner/test_factory_read.py`.
- 403 for a missing, wrong or revoked key, and for every key but this one and the owner's own console read key.

## Revoke
`python3 tools/owner_scripts/3445_factory_read_key.py --revoke` deletes the secret and deploys the console again: the old key stops when that deployment is live (rotate = `--revoke`, then run it again). `--check` changes nothing.

## Under the hood
`tools/console/console_part.js` (route `/api/console/factory`) answers from the rows the factory already pushes (`now`, `journal` = the small snapshot, `health`) and the diary, question and to-do tables; nothing new is pushed per read. D1 budget: `factory_api_read` in `tools/runner/d1_budget.json` (at most one uncached read a minute: merge cards are looked up only for the shown questions). The `now` row carries each worker's lane and PR and the allowed count; the diary push (`journal_view.events_tick`) backfills 48 h (`journal_view.EVENTS_BACKFILL_S`).
