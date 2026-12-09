# Factory journal: the shared API (#2761, part 5 of #2756)

One route, `/api/console/journal` (tools/console/console_part.js). READ and ADD only.

- `GET` (key `JOURNAL_READ_KEY`, or the owner's console read key, which the console's journal tab uses): the pushed journal row (the last 24 h of events, requested / cap / actual lanes, the actual worker count, open incidents), `incident` (the newest resolved incident, or `unknown`), the same timestamped `forecast` as the console view (priority order, blockers, source, `updated_at`, unknown ETA = null with its reason), and `added` (the last 50 added entries, newest first). No row yet = `state: "unknown"`, never 0.
- `POST` (key `JOURNAL_ADD_KEY`): body `{text, kind: "note"|"correction", task?, corrects?}`. The server sets `source` (`dot-api`) and the time; a sender naming `source`, `at`, `id` or anything else is refused (400). Text: one line, printable ASCII, 3-100 characters, and the same secret / email / phone filters as `factory_journal.append` (one shared corpus: `tools/runner/testdata/journal_add_corpus.json`). At most 20 adds an hour (429), the D1 budget in `tools/runner/d1_budget.json` (`journal_api_add`, `journal_api_read`).
- `items` (#2782): the cached title, state, labels and last-updated time of each issue / PR the events name (`tools/runner/journal_items.py`, copied once per tick from the existing gh_cache snapshot; no GitHub request per item). `f` is `ok`, `stale` (older than 30 min; `r` = when it was refreshed) or `missing` (the cache never had it: no title). `items.at` is the last refresh pass.
- Every other method (PUT, PATCH, DELETE, HEAD, OPTIONS) is 405. The table `journal_adds` (migration 0010) refuses UPDATE and DELETE with triggers. A correction is a new entry that names the old one in `corrects`.
- An added entry is data only: no gate, runner or dispatcher reads it (`tools/runner/test_journal_api.py` checks that no factory code names the table, the route or the keys). It is never an owner approval or a command.
- Deny by default: a key that is not set as a secret means 403. Replace or remove the secret and the old key stops working at once.

## Owner decision, NOT done here
Issuing a credential to the Dot (setting the `JOURNAL_READ_KEY` / `JOURNAL_ADD_KEY` secrets on the Pages project and giving the Dot the values). This task creates no key and grants no access; until the owner decides, both keys are unset and the API answers 403 to everyone but the owner's own console read key (read only).
