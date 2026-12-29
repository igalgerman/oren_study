# Plan #6443: the factory's console data moves to the factory server

Plan only, nothing moves here. Aim: Cloudflare serves the game, the owner's open cards and ONE small summary. No paid plan.
Free limits a day, for the whole account: 5,000,000 rows read, 100,000 rows written, 100,000 Worker requests; storage 500 MB a database.

## 1. Today

**Not measured per table.** The cloud session that wrote this has a Cloudflare token without analytics access, so `tools/d1_meter.py` and Query Insights
could not be run. Reads below are earlier live readings quoted on #4671 and #6443. Writes are the budget of `tools/runner/d1_budget.json` (caps and
estimates, not readings). `?` = no number. Step 1 fills the gaps.

| Table or job | Rows read a day | Rows written a day | After | Why |
|---|---|---|---|---|
| Whole account | 28 Dec: 88% used by 10:49 Israel; an earlier 24 h: about 0.90M | budget 84,800 | - | |
| `questions`, `question_why`, `question_card`, `merge_cards`, `merge_card_links`, `pending_answers`, `con_later`, `todos`, `notices` | 28 Dec, 04:00-05:36Z, about 358k sampled: merge cards 31%, reasons 25%, questions 18% | in "console small", 2,000 | **Stays, open only** (and answered in the last 24 h); history moves | the phone must answer with the server down; history is only read by the factory |
| `events` (diary) | ? | 33,600 | **Moves** | the largest console writer; only shows the past |
| `console_state`, `topics_view`, `console_projects` | state reads in the factory API cap | 4,800 | **One summary row stays**, the rest moves | the phone needs one view, not one row per screen |
| `con_waits` | ? | 4,000 | **Moves** (inside the summary) | factory estimates |
| `journal_adds` | cap 75k (with the journal reader) | in "console small" | **Stays** | an outside reader adds rows with the server down; tiny |
| `gh_events` (GitHub webhook) | ? | 7,200 | **Deleted** | it only saves polling; the server can poll GitHub itself, if step 7's check holds |
| `console_msgs`, `console_cmds` (phone to factory) | cap 29k | in "console small" | **Stays** | the phone writes them with the server down |
| `con_sessions`, `con_login`, `con_clients`, `con_txn`, `con_tokens`, `con_otc`, `con_mail`, `push_subs`, `push_subs_key`, `site_keys`, `con_gen` | ? | in "console small" | **Stays** | sign-in, phone push, keys, cache mark |
| `old_console_hits` | ? | ? | **Deleted** if no hit for 14 days | left from the old address |
| Factory API job (outside reader) | cap 53,280 an hour (worst case 1.28M) | 0 | **Stays**, answers from the summary | |
| Factory pollers (to-dos, commands, backup) | caps 6,000, 1,200, 100 an hour | 0 | **Replaced** by one "anything new?" read a minute | the server holds the master copy |
| Game tables (`saves`, `famsave`, `famdev`, `famuse`, `famtry`, `save_hist`, `meta`, `diag`, `evlog`, `tts_*`, `dot_audit`, `drop_files`, `push_subs`) | 27 Dec, part of a day: a voice clip count was about 53%; health check cap 50,000 an hour | deploy walks 6,000, new clips 6,000, clip publish 1,200 | **Stays** | the game; play data does not move |
| Voice clip move (#5789) | ? | 20,000 while it runs | **Deleted** when done | one-time job |

## 2. Expected daily use after the move (estimates, to be checked in step 8)

| Limit | Console | Game | Total | Today |
|---|---|---|---|---|
| Rows read (5M) | at most 0.15M = 3% (500 phone loads x 250 rows, one poll a minute) | at most 1.2M = 24% (the health check's cap) plus family use, not measured | about 27% plus family use | 88% before midday on 28 Dec |
| Rows written (100k) | about 5,000 = 5% (summary at most once a minute 1,440, cards and phone taps about 3,500) | 13,200 = 13% | 18%; with the 15,000 kept for family saves 33% | 85% (budget) |
| Worker requests (100k) | under 10% | ? | ? | ? |
| Storage (500 MB a database) | under 2% (open cards and one row) | unchanged by this plan | - | ? |

## 3. The phone while the server is down

- The console page stays on Cloudflare. Open cards, to-dos and merge cards already there are still shown and can be answered; the answer is saved there.
- Messages and control taps queue there. The server reads them when it is back; a command that is too old does nothing, as today.
- No new card, merge or command happens while it is down. The page shows the summary as old, and the down alarm of #5520 tells the phone.
- **Changes for the owner:** the full diary and old answered cards leave the web page. The summary keeps the last 20 problem events. The rest is read on
  the server through the herdr phone app (#5303), so it is not available while the server is down. No new open port, service or key.
- An owner answer counts only from the Cloudflare record, as today. The server copies it and never creates one.

## 4. Backup and undo

- New store: one SQLite file on the server. Nightly `sqlite3 .backup` into a new file, added to the existing encrypted off-server backup (`tools/backup/`).
  Check: a restore onto an empty folder opens and has the same row counts. #6460 (restore picks an old copy) is fixed first.
- Before every step: a private export of the tables it touches (`wrangler d1 export`), never in git.
- Undo of steps 2-7: each sits behind one config switch; switch back, and the old writer and reader run again against the untouched tables.
  Rows written only to the server meanwhile are copied back by a one-time script that step 6 writes (private, `wrangler d1 execute`): the site has no route that takes answered rows.
- Step 9 is the only one with no undo but the backup.

## 5. Steps (separate tasks, in this order)

| # | Task | Check |
|---|---|---|
| 1 | On the factory machine: `python3 tools/d1_meter.py`, `--writers <yesterday>`, and Query Insights per query (reads and writes, both databases) | section 1 has no `?` for reads; counts only |
| 2 | Server store with the console's tables, and its backup | restore test above |
| 3 | Diary writes to the server only | `--writers` shows no `INSERT events` |
| 4 | One summary row replaces the state pushes and waits; page, factory API and down alarm read it | every console screen test passes; one `console_state` row changes |
| 5 | Factory scripts read cards from the server; one "anything new?" read a minute | a test with a fake counts one read a minute; a phone answer reaches the server |
| 6 | Answered cards older than 24 h move to the server | row counts match on both sides |
| 7 | Stop the GitHub webhook, the server polls | a full day under GitHub's own limit, and a new issue is seen within 2 minutes |
| 8 | Measure a full day | under 35% reads and writes, or the next top reader is named |
| 9 | Drop the unused tables. An irreversible delete: ask the owner first | 14 quiet days, export saved |

## 6. How it fits other work

- Needs the factory running on the server first: the cutover of #5303 and the health checks and down alarm of #5520. Neither is repeated here.
- The repo move (#796) moves the game tree and its deploy. Steps 2-7 change only `tools/`, so they do not wait for it and do not touch the game database.
- #5998 (one daily cap on diary events) is no longer needed once step 3 is done. #4671 stays the place for read fixes until then.
- Play data stays where it is: this plan moves none of it, so there is no question for the owner about it. The separate decision in #5516 is not changed.
