# Game health (#1069): site, device errors, coverage, confusion and content checks, with a private weekly page

Written 2026-11-29 01:35 (Israel). Design only: this PR adds no game or runner code, only this doc and its guard test
(`tools/test_game_health_design.py`). Section 11 is the list of build issues (small, with `Blocked by`).
Sibling of #1068 (system health, `docs/design/1068-system-health.md`): the same red-only alarm, the same self-healing ladder and limits (section 6),
the same dead-man. Where #1068 already measures something about the game (G1 site up, G2 deploy age, G3 audio coverage) this doc **reads that metric and
does not measure it again** (section 12).

Hard rules for everything below:
- **Play data stays private (#786).** Anything derived from play (events, per-session rows, per-screen numbers, the weekly page) lives only in the private
  stores (section 2). GitHub gets a *conclusion* as a task ("make mission X easier"), built from a closed template and ids, never a number, an answer, a word of the kid or a time per day.
- **Zero tokens** for every check and for the per-session analyzer. The only LLM step is ONE weekly Opus verification (section 9), a cloud scheduled task.
- **No new tracking** beyond what a check needs: of all 13 checks only one (broken images, E4) needs a new event, and it reuses the `err` kind.
- Out of scope: new game features; tracking beyond these checks.

## 1. What exists already (nothing below is built from scratch)

| Piece | Where | Used for |
|---|---|---|
| Event log: `track(kind, data)` in `oren2/index.html` (#348), kinds `ss` (device), `scr` (screen, `from`, `ms` on screen), `mis` (mission opened, `m`, `lv`, `via`/`auto`), `q` (question, hashed id), `ans` (`ok`, `ms`), `au` (`ev` play/end/fail/missing/http, `src`, `why`, `sn`, `st`), `help`, `pop`, `retry` (`what`), `idle` (30 s no answer), `tap` (`s`, `tg`), `vis`, `err` (`msg`, `at`, `rej`, plus screen/mission/question), `perf` (`load`, `dcl`, `ttfb`), `lf` (long frame), `sync`, `voice`, `hero`, `newday`, `se` (session end), `mdone`/`mskip`/`mleft` | E1-E4, C*, K*, N4 |
| D1 table `evlog`, family id only as a 6-char hash, 365 days (`oren2/cf/tools/make_worker.py`); `GET /api/log/raw` (paged, key), `/summary`, `/review`, `/digest` (the 5 stuck places) | the data and the readers |
| `tools/playlog.py`: `fetch_new`, `fetch_day`, `merge`, `summary(ev)` (sessions, missions with time on screen, repeats, silent voice waits, mission ends done/skip/left), private folder `HOME`, read key from env or `.env` | the engine's reader; `summary()` is the **template of the 28 Nov private analysis** (section 10) |
| `oren2/ci/tour.js` (#618): scripted core flows on a live URL, throwaway family, `TOUR: PASS|FAIL` | S3 base (synthetic play) |
| `oren2/tests/walk.js` (#745): `walkScreens`, `walkLine` | S3 (every screen) |
| `oren2/tests/kidtext.test.js` (#422): four text rules over all kid text and generators | N1, N3 |
| `oren2/cf/tools/voicemissing.js` (#400), `pregen.js`, `voicecheck.js`; `au` `missing` events | N2 |
| `cmItems()` in `oren2/index.html`: every world, building and activity with id, area and state | C1 universe |
| `tools/test_no_playdata_to_github.py` (#786): any module that reads play data and writes GitHub, or writes a repo path, fails CI | the privacy guard (section 8) |
| #1068 alarm path, ladder, `beat`, `actions.log`; `tools/file.py` filer; `canary.py` | sections 6, 7 |

## 2. Where the data lives (one table, all private)

| Data | Place | Retention |
|---|---|---|
| Raw events | D1 `evlog` (exists) | 365 days (exists) |
| Per-session rows, per-screen/mission/question-kind rollups, coverage map, state of every check (colour, since, ladder) | `HOME/game_health/` on the PC: `sessions.jsonl`, `rollup.jsonl`, `coverage.json`, `state.json`, `actions.log` (HOME = the private folder of `tools/playlog.py`, outside the repo, `.gitignore`d like `playlog/`) | rows 400 days, rollups 400 days |
| The weekly page and its json (what the owner opens on the phone) | D1 `meta` rows `ghpage` (newest) and `ghw:<ISO week>` (12 weeks), written by the PC with the parent key (`PUT /api/log/health`, parent key only; the read token cannot write); served by `GET /api/log/health` (key or the review cookie, as `/api/log/review`; never linked from the game) | 12 weeks |
| Site and CI numbers that carry no play data (probe times, synthetic walk result, deploy age, voice-missing count) | `HOME/game_health/rollup.jsonl` too (one folder, one retention rule) | 400 days |
| Neutral issues on GitHub | `igalgerman/oren_study`, title + template text only (section 8) | normal |

No new secret, no new table (D1 `meta` exists), no new poller process: the engine runs as ONE watchdog step `game_health_tick` (a failing step never skips the others, #445), plus the per-session step.

## 3. The engine and the two modules (this split is the privacy design)

Two Python modules under `tools/`, so the existing CI guard can hold each to one rule:

1. `tools/game_health.py` (**reads play data, may never write GitHub**; listed in `STRICT` of `test_no_playdata_to_github.py`): fetches events (`playlog.fetch_new`), runs the per-session analyzer and all checks, writes the private folder, builds the page, `PUT`s it to D1, and writes `HOME/game_health/conclusions.json`: a list of `{check, area_id, kind, since}` where `check` is a check id (E1..N4), `area_id` an id from the universe (section 5.1) or a screen/mission id, `kind` one of a fixed set. Nothing else crosses to the filer.
2. `tools/game_health_file.py` (**never reads play data, writes GitHub**): reads `conclusions.json`, validates every field against the closed lists (check ids, `kind` set, area ids that exist in `oren2/ci/universe.json`), fills the fixed Hebrew/English templates (section 8) and files through `python3 tools/file.py issue` (duplicate check, labels, repo registry; CLAUDE.md "Where things go"). An unknown field or id = dropped and logged, never posted.

The engine's per-check functions are pure (events in, result out) so tests run on fixture events.

## 4. Thresholds

Thresholds live in `config.toml` `[game_health]`, one line per check (`E1 = [yellow, red]`), tuned by the orchestrator inside the bounds. They are **initial**; rule R-CAL: after 14 days of history `game_health.py --calibrate` (private output only) prints each metric's p75/p95 and the orchestrator updates the config in one PR. A check with too little data (`n` below its minimum, named per check) is grey ("no data"), never red. A relative threshold ("2x the median of the same kind") is used wherever play differs by day, so one slow day cannot turn a screen red.

Colours: green / yellow (card + weekly page only) / red (alarm path of section 6). Overall = worst non-grey.

## 5. The checks

Action classes as in #1068: **A** = safe automatic fix, **E** = an automatic issue (neutral, from a template), **O** = owner told (only when no A or E path exists, or the fix failed twice). **Source** names the event/tool; **Data** says where the numbers live (section 2).

### 5.1 SITE: up, speed, deploy age, synthetic play of every screen

| ID | Check | Source | Formula | G / Y / R | Auto action | Data |
|---|---|---|---|---|---|---|
| S1 | site up | #1068 **G1** (one probe of the site root every 5 min) | read, not measured again | as G1 | as G1 (rerun the last green deploy once, P0 issue if still down) | #1068 `.runs/health/` |
| S2 | deploy age | #1068 **G2** | read | as G2 | as G2 | #1068 |
| S3 | load speed, synthetic | the same probe: time to first byte and full download of `index.html` (already in the probe's response, no extra request) | median of the last 12 probes (1 h) | TTFB < 0.8 s and total < 2.5 s / < 1.5 s and < 5 s / worse | E: P2 "site is slow" (names TTFB vs total, no play data); A: none (Cloudflare) | rollup |
| S4 | load speed, real devices | `perf` events (`load`, `ttfb`), per device class from `ss` (`dev`, `net`) | p75 of `load` over 7 days per `dev`, n >= 20 | < 3 s / < 6 s / >= 6 s on `phone` or `tablet` | E: P2 "game loads slowly on <device class>" | rollup |
| S5 | synthetic play of every screen | new `oren2/ci/screens.js`: opens every screen id of `universe.json` on production (throwaway family, as `tour.js`), at 390x844 and 1366x768, with `walk.js`; a screen passes when it opens, shows its main control, throws no script error, the back control works (#745 rule). Runs after every deploy (the deploy workflow's tour step) and nightly | `walkLine('every screen opens', w)` | all pass / one fails once (rerun) / a screen fails twice | A: rerun once; E: P1 `bug` "screen X fails to open" (the screen id is the area id); a screen that failed on the previous deploy and passed before it also carries the /undo hint as in #618 | job log only (no play data in it) |

### 5.2 ERRORS from real devices

All from `err`, `au`, `retry`, `sync`, `lf` (no personal data: the events already carry ids, numbers and short code strings; family is a 6-char hash).

| ID | Check | Source | Formula | G / Y / R | Auto action | Data |
|---|---|---|---|---|---|---|
| E1 | script errors | `err` (`msg`, `at`, `rej`, `s`, `m`) | signature = hash(`at` + first 60 chars of `msg`); sessions with an `err` / sessions, 24 h (n >= 5 sessions); and distinct signatures | < 5% and no new signature / a new signature seen once, or 5-15% / a signature in >= 2 sessions or the share > 15%, or a signature that first appeared after the latest deploy | E: P1 `bug` "script error at <at> on screen <s>" (code location and screen id only: they are code, not play); the issue is searched by signature first (open and closed; closed -> reopen + comment) | rollup |
| E2 | failed loads and saves | `retry` (`what` = save/voice), `sync` (failures `n`), `au` `ev:http` with `st` >= 400 | sessions with any of these / sessions, 24 h | < 5% / < 15% / >= 15% or a `save` retry reached `n` >= 3 in >= 2 sessions | E: P1 `bug` "saves fail on <device class>" (no counts) | rollup |
| E3 | missing / failed audio | `au` `ev` fail / missing / http; silent voice wait = the existing `summary()` rule (a fail or missing with no `play` after it) | silent waits per 100 sentences played, 24 h (n >= 50 sentences); the top sentence ids `sn` | < 1 / < 3 / >= 3 | A: dispatch the pregen workflow once (new sentences have no audio yet) and re-check in 30 min; E: P2 "sentence <sn> has no voice" (the sentence id is a content id; the text is read from the repo at filing time, never from play) | rollup |
| E4 | broken images | **new, the only new event**: a capture-phase `error` listener on `<img>` in the core adds `track('err', {rs:'img', at:<src path without query>})`; no new kind, existing caps and privacy rules apply | sessions with an `rs:'img'` error / sessions, 24 h | 0 / one / >= 2 sessions | E: P2 `bug` "image <path> fails to load" | rollup |
| E5 | long frames | `lf` (`ms`) | p95 of `lf` per `dev` over 7 days, n >= 50 | shown on the weekly page only (grey/yellow, never red: a slow phone is not a defect to alarm on) | none | rollup |

### 5.3 COVERAGE: what exists against what is reached

**5.3.1 The universe.** A committed file `oren2/ci/universe.json`: every screen id (`#screens > .screen` ids and sub-screens), every world with its levels, every building and activity (from `cmItems()`), every mission id and its `gate` (`always` or `unlock`). It is a list of ids, not play data, so it may live in the repo. It is generated by `oren2/ci/universe.js` (Playwright, as `kidtext.test.js` reads the game) and a CI check fails when the committed file differs from a fresh run (as `buildcheck.py` does for the build), so the map can never go stale.

**5.3.2 Reached.** Reached = an id seen in `scr.s`, `mis.m` / `mis.lv`, `hero.m`, `mdone` / `mskip` / `mleft` within the window. Computed over 28 days.

| ID | Check | Source | Formula | G / Y / R | Auto action | Data |
|---|---|---|---|---|---|---|
| C1 | coverage map | universe + reached | per area: reached / (items with `gate: always`); items with `gate: unlock` listed apart ("not open yet", never counted against) | weekly page only | none | `coverage.json` |
| C2 | never visited | universe + reached | items with `gate: always` and zero reaches for 28 days | 0-2 / 3-8 / > 8 items, **and** an item at 56 days with zero reaches | E: P2 `needs-triage` "nobody opens <area_id>: show it better or remove it" (a design question; the inbox decides by the Simplicity rule: prefer removing) | `coverage.json` |
| C3 | unreachable | S5 (a screen S5 cannot open) | S5 failed twice | - / - / any | same as S5 (a defect, P1) | job log |
| C4 | dead ends | `scr`, `se`, `idle`, `vis` | for a screen with >= 10 entries in 28 days: share of entries after which the session ends (`se`, or `vis` 0 with no later event) or goes idle >= 2 in a row, with no `scr` exit within 60 s | < 15% / < 30% / >= 30% **and** >= 2x the median share of all screens | E: P2 `needs-triage` "make <screen> easier to leave" | `rollup.jsonl` |

### 5.4 CONFUSION signals per screen and mission

Per screen id (`scr.s`) and per mission id (`mis.m`), 28 days, minimum 10 visits (else grey). Each is a **rate per visit**; red needs **both** an absolute floor and >= 2x the median of all screens of the same kind (screen / mission), so a small kid's naturally uneven play does not alarm.

| ID | Signal | Source | Formula | Y floor | R floor | Auto action | Data |
|---|---|---|---|---|---|---|---|
| K1 | quits | `mleft` vs `mdone` / `mskip` | `mleft` / (`mdone` + `mskip` + `mleft`) | 25% | 40% | E: P2 `needs-triage` "make mission <m> easier / shorter" | rollup |
| K2 | long idle | `idle` (30 s no answer), `q` | idle events per question shown; a screen or mission with no question is skipped (#4073) | 0.15 | 0.30 | E: same template, kind `idle` | rollup |
| K3 | wrong taps | `ans` `ok:0`; `tap` with no `scr`, `ans`, `au` or `mis` within 1.5 s after it, an event logged in the same millisecond but after the tap counts, one before it does not (#4185); taps that only change a choice (`button.sdp` sudoku pictures, `button.sw`, `button.tbtn` pixel colours and tools, `button.lg` logic-grid legend) are never dead; dead taps stored with an older rule (no `dtv` = 2 on the rollup row) are not used in the 28-day result | wrong answers beyond the 2nd in a row per question, plus dead taps per visit | 0.3 | 0.6 | E: kind `wrong` | rollup |
| K4 | back-and-forth | `scr` sequences A -> B -> A within 10 s, >= 2 times in one session | sessions with the pattern on this screen / sessions that visited it | 20% | 35% | E: kind `bounce` | rollup |

One issue per (area, kind), de-duplicated by the key `Game health: <check> <area_id>`; the number of confusion issues filed is capped at 3 new per week (a backlog of "make X easier" must stay readable), the rest wait on the weekly page.

### 5.5 CONTENT checks

| ID | Check | Source | Formula | G / Y / R | Auto action | Data |
|---|---|---|---|---|---|---|
| N1 | missing nikud | `kidtext.test.js` rule `nonikud` (exists, runs in CI on every PR) | the suite result | pass / - / fail | the PR fails (exists); nothing new | CI |
| N2 | missing voice | `voicemissing.js` count after the deploy pregen (the #1068 **G3** metric) + live `au` `missing` / `fail` (E3) | sentences without audio | as G3 | as G3 + E3 | #1068 |
| N3 | untranslated / placeholder text | new rule `latin` in `kidtext.test.js`: Latin letters (2+) or `undefined` / `null` / `{{` / `${` inside kid Hebrew text, outside an allow-list of the English-learning words (the list is the existing English word bank) | the suite result | pass / - / fail | the PR fails; the suite prints the screen id | CI |
| N4 | difficulty from success rate | `ans` (`ok`, first answer per `q`), `mis.m` | first-try success rate per mission id, 28 days, >= 30 first answers | 45-92% / 35-45% or 92-97% / < 35% or > 97% | E: P2 `needs-triage` "mission <m> looks too hard / too easy" (kind `hard` / `easy`); never an auto change of difficulty | rollup |

N1 and N3 live in CI (a pre-merge gate is stronger than a post-hoc alarm); they appear on the weekly page only as "pass", so the page never repeats what CI blocks.

## 6. Red only, de-duplicated, self-healing (as #1068; nothing new here)

- **Only red alarms.** Yellow is shown on the weekly page and the #1068 card only. A red calls the #1068 alarm path (`watchdog.alarm("game:<id>", subject, text)`, the existing de-duplication, one console notice) **only when the ladder below reaches its last step**. Back to green is not an alarm (it is folded into the daily line). The alarm text carries the check id, the area id and the action state, never a number from play.
- **Ladder** (per check, state in `state.json`): (1) a red with an A: run it once, at most **one auto-fix per rule per hour**, logged (`actions.log`: time, check, action, result); (2) look again after 10 min (30 for slow checks); green = done, counted in the daily line; (3) red again: one retry after an hour; failed twice = stop, record, ONE owner notice naming the check and both attempts, silent for 24 h unless it goes green and red again; (4) a red with no A: ONE issue from the template (search open and closed first; open -> comment, closed -> reopen + comment; at most **3 new game-health issues a day**, 3 confusion issues a week); the owner is told only if it cannot be filed.
- **Never** (tested, as #1068): force push, bypass a check or gate, kill a process by name pattern, edit settings or permissions, merge anything (only the runner merges, #636), touch `oren2/` code, write to `main`, change a mission's difficulty or content by itself.
- **A actions here** (all use existing mechanisms): rerun S5 once, rerun the last green deploy once (S1), dispatch pregen once (E3). Everything else is E.
- **Dead-man**: the engine writes `HOME/game_health/game_health.beat` at the end of every successful tick; `beatcheck.py` (the #1068 H5 extension) reads it with the same 15-minute rule. The weekly page shows `ישן` after 48 h without a push (computed in the Worker, so it works with the PC off).

## 7. Per-session analyzer (the orchestrator's addition: zero tokens, after every session)

`game_health_tick` runs every 5 minutes. A session (`sid`) is **finished** when it has an `se` event, or 30 minutes passed with no event. For every newly finished session it appends ONE row to `HOME/game_health/sessions.jsonl` (private, never leaves the PC and D1):

`{sid, day, dev, os, br, net, dur_s, screens, mis_started, mis_done, mis_skip, mis_left, q, ans_ok, ans_wrong, help, idle, silent_waits, errs, retries, flags}`

and per-screen / mission / question rows into `rollup.jsonl` (the inputs of K*, C4, N4). `flags` are deterministic and named: `error` (an `err`), `silent_voice`, `stuck` (idle >= 2 in a row on one question), `bounce`, `dead_end` (the session ended on a screen C4 knows as a dead end), `short` (< 60 s with no mission). The row is the machine form of what `playlog.summary()` already prints for a day; the engine reuses `summary()`'s event-grouping code instead of a second implementation (a refactor into `playlog.sessions(ev)` is the first step of build issue G3).

The flagged sessions are the input list of the weekly verification (section 9). A flag is never an alarm by itself, and never goes to GitHub.

## 8. Privacy (#786): how it is enforced, not just promised

1. **Stores** (section 2): play-derived data only in `HOME/game_health/` and D1. `HOME` is the private folder of `tools/playlog.py`; `.gitignore` gets `game_health/` and `game_health*.json` (the existing `IGNORE_LINES` test is extended).
2. **Module split** (section 3): the module that reads play cannot write GitHub (CI `STRICT`, now including `tools/game_health.py`, `tools/game_health_sessions.py` and `tools/runner/game_health_tick.py`); the module that writes GitHub never reads play and accepts only a closed vocabulary.
3. **Closed templates.** GitHub text is built only from: `check` (a fixed id), `kind` (fixed set: `slow`, `error`, `save`, `voice`, `image`, `hidden`, `leave`, `quit`, `idle`, `wrong`, `bounce`, `hard`, `easy`, `broken`), and an `area_id` that must exist in `universe.json`, or a code location (`at`) that exists in the source tree at the head of `main`. Title = the task: `Make <area name> easier` (the area name is read from the repo, in Hebrew with nikud for kid-facing names or plain for parent-facing). Body = one conclusion sentence + the check id + the acceptance ("the automatic check <id> is green after the change") + `Source: game health <check id>`. **No numbers, no percentages, no minutes, no sentences or words the kid said or answered, no times of day, no session ids.** The reason a check fired is `<check id> red` and nothing more; the detail is recomputed privately from the read key (as CLAUDE.md says for cloud sessions).
4. **Tests that guard it** (build issue G1, written first; they run in CI in the `tools` job):
   - *Sentinel test*: fixture events are seeded with unique sentinels (a made-up screen word, a kid answer string, a family id, a time, a sid, numbers such as 4137); the engine runs end to end; the test asserts that none of the sentinels appears in `conclusions.json`, in the issue/comment text produced by `game_health_file.py` (dry-run mode, which prints what it would send), in any alarm text, or in any file under the repo. A leak = FAIL with the sentinel name, never its value in a log line.
   - *Vocabulary test*: `game_health_file.py` rejects a conclusion with an unknown key, a `kind` outside the set, an `area_id` not in `universe.json`, a free-text field, or a number-looking field.
   - *Static test* (this PR): `test_no_playdata_to_github.py` `STRICT` lists the three modules; `tools/test_game_health_design.py` checks that this doc contains none of the private markers (family-id-shaped hex, session-id-shaped tokens, names from `~/.oren/private_names.txt` when present).
5. **Owner-facing page** is in D1 behind the key, never public; screenshots (#462 shots) are linked from the page only through the existing `/api/log/review` URLs (owner key), never copied into the repo or an issue.
6. **The weekly Opus step** (section 9) reads through the read key in a cloud session and posts only conclusion lines; its written report is the session's own output (the owner's Claude account), never GitHub.

## 9. The weekly report and its Opus verification

**The page** (`GET /api/log/health`, Hebrew, RTL, one view, no buttons, opens on the owner's phone and desktop): one big word `הכל תקין` / `יש בעיות` (the same words as the #1068 card), the red list first with the action state of each (`מתקן` / `נפתחה משימה` / `צריך אותך`), then SITE, ERRORS, COVERAGE (the map as plain rows per area: reached or not, with the never-visited list), the 5 screens with the most confusion, CONTENT, and a "better / worse than last week" line per area. It is rebuilt by the PC after every session tick (at most once an hour) and has a weekly snapshot `ghw:<week>` on Sunday 20:00 Israel. It shows `עודכן לפני X` and `ישן: אולי המחשב כבוי`.

**Weekly verification** (the only LLM step; Opus, effort high, a cloud scheduled task `Oren game health (weekly)`, Sunday 20:30 Israel, fresh session, per `docs/agents/cloud-tasks.md`; it stops at once while that file is not on main, like the other two): reads `GET /api/log/health?fmt=json` and, for each flagged session and each red or yellow check, the matching raw events (`/api/log/raw?sid=`) with the read key, and answers one question per flag: *is this a real problem in the game, or an artefact (a test device, a parent playing, a sleeping tab)?* It writes (a) its report as the session's own output, in English with a one-paragraph Hebrew summary without numbers for the owner (the #1172 "Hebrew owner report" shape), (b) ONE comment `RESULT: GAME HEALTH <week> confirmed: <check-id/area-id list>; dismissed: <list>` on the rolling issue `Game health (weekly)` (ids only; this is the single GitHub line), and (c) nothing else. A confirmed flag whose neutral issue does not exist yet is handed to the filer by the same ids (never by free text). It never edits, merges, labels or posts a number. Silent for 26 h after its slot: ONE note to the orchestrator (the retro rule), never to the owner (#899).

Cost note: weekly, one Opus session reading about one week of private rows: a single run's worth of usage once a week; everything else costs zero tokens.

## 10. Method: the 28 Nov private play analysis as the template

The analysis of 28 Nov lives in the owner's private folder (not readable from a cloud session, and this doc quotes nothing from it). Its method is the one `tools/playlog.py summary()` and `/api/log/digest` encode, and the engine reproduces it step by step:
1. group events by session; 2. per session: device line, missions in order with time on screen and why they started (tap or auto), repeats of a mission or question; 3. questions right/wrong; 4. mission ends done / skip / left; 5. silent voice waits (a `fail` or `missing` with no `play` after it); 6. the places where the child got stuck most (wrong answers, 30 s silences, errors), each with a screenshot link.

Build issue G4 has a **local replay step**: on the owner's PC the engine is run on the same days and its output is compared with the private analysis; any difference is fixed in the engine (the comparison output stays in `HOME`, nothing is posted). Findings the analysis found by reading and the engine cannot yet find become new rules here (a section 5 row), filed as one issue.

## 11. Build issues (small; the orchestrator files them with the duplicate check, `tools/file.py`)

Lane: `tools/` + tests = `pack`; touching the game core (G9, G10) = `core`. Model proposal (the orchestrator proceeds unless the owner objects): `sonnet` for all except G4, G6, G12 (`opus`, effort high: statistics, privacy, the verification prompt). Python tests are auto-run by the CI `tools` job (`tools/test_*.py`, `tools/runner/test_*.py`); the game-side ones are added to existing suites (`kidtext`, `voice-stats`) so no new `budget.txt` line, except G9 (one line, #187).

| # | Issue | Content | Blocked by | Tests |
|---|---|---|---|---|
| G1 | Privacy skeleton first | modules `game_health.py` (stub with the store layout), `game_health_file.py` (closed templates, vocabulary, dry-run), `.gitignore` lines, `STRICT` entries, `conclusions.json` contract | none | the sentinel test, the vocabulary test, the static test (section 8.4): written first, green on the stub |
| G2 | Universe | `oren2/ci/universe.js`, committed `oren2/ci/universe.json`, CI freshness check | none | json lists every screen id and every `cmItems()` id; stale file fails CI |
| G3 | Session analyzer | `playlog.sessions(ev)` refactor from `summary()`, `sessions.jsonl` row, flags, rollups, finished-session rule, `game_health_tick` step with `beat` | G1 | fixture days: row per session, each flag, a session cut by a missing `se`, idempotent re-run |
| G4 | Errors + confusion + difficulty checks | E1-E3, E5, K1-K4, N4, C4 with thresholds in `[game_health]`, grey below minimum n, the relative-to-median rule, `--calibrate`; local replay of the 28 Nov method | G3 | boundary tests per check G/Y/R, grey with no data, one slow day does not turn red, signature de-dup |
| G5 | Coverage checks | C1-C3, the map, never-visited, the 28/56-day rules | G2, G3 | fixture reached sets vs a fixture universe; `gate: unlock` never counted |
| G6 | Weekly page | Hebrew RTL page, `PUT/GET /api/log/health` (parent key writes, key reads), `ghpage`/`ghw:<week>`, stale line, `fmt=json`, worker size and key tests | G4, G5 | `worker.test.js`-style payload test; a read token cannot PUT; no key = 401; 390x844 and 1366x768 screenshots (fixture data only) |
| G7 | Site checks | S3 from the #1068 probe, S4 from `perf`, S1/S2/N2 shown from #1068 | G3, #1068 H3 | boundaries on fixtures; S1/S2/N2 are read, a test asserts no second probe |
| G8 | Synthetic walk of every screen | `oren2/ci/screens.js` with `walk.js`, throwaway family, after-deploy and nightly runs, `walkLine` result into S5/C3 | G2 | the walk fails with the list of broken screens on a seeded broken screen |
| G9 | Broken-image event (core) | capture-phase `<img>` error listener -> `track('err', {rs:'img', at})` | none | one case in an existing suite (broken img -> one `err`, no query string, cap respected) |
| G10 | Content rule `latin` (core test only) | new rule in `kidtext.test.js`, allow-list from the English word bank | none | the suite fails on a seeded `undefined` and on stray Latin, passes on the English-learning words |
| G11 | Red alarm, ladder, filer wiring | red -> #1068 alarm path at the end of the ladder; A actions (rerun S5, rerun deploy, dispatch pregen); `game_health_file.py` -> `tools/file.py`; caps (3/day, 3 confusion/week); the "never" list | G1, G4, G5, G7, G8, #1068 H6 | ladder on fakes; one alarm per red; caps; never-list static check |
| G12 | Weekly Opus verification | the cloud scheduled task prompt in `docs/agents/cloud-tasks.md` (section "Game health weekly"), the rolling issue `Game health (weekly)`, the silent-26 h note, the ids-only RESULT line | G6, G11 | the prompt file check; the relay test (as the retro relay); a test that the RESULT line carries only ids |
| G13 | Docs + owner line | FLOW.md section "Game health", HOWTO.md Hebrew line (what the page is, what `ישן` means; no owner step) | G6 | docs check in CI (links; the private-marker scan of this doc's test) |

Order: G1, G2, G9, G10 in parallel; then G3; then G4, G5, G7, G8 in parallel; then G6, G11; then G12, G13.

## 12. Folded in or referenced (no duplicates)

- **#1068 system health**: shares the alarm path, ladder, limits, dead-man and the card. Its G1 (site up), G2 (deploy age), G3 (audio coverage) are S1, S2, N2 here: **read, never measured twice**. The 'system OK' card may show a single line "game: ok / n red" linking to this page (a #1068 H8 detail, not built here).
- **#348 event log, #641 raw, #462 shots / review / digest, #1059 playlog merge**: the data and readers; unchanged.
- **#618 tour / regression tour**: S5 is its sibling for "every screen"; the tour stays as is.
- **#745 walk helper**: S5, C3 use it. **#422 kidtext**: N1, N3. **#400 voicemissing + pregen**: N2, E3 action.
- **#786 / #790 privacy tests**: extended (STRICT, ignore lines), not replaced.
- **#1067, #1057, #710**: system-flow rules, not game; not touched.

## 13. Decisions made here (the owner can override; none is a KEEP item)

- One engine in Python, one private folder, the page in D1 `meta` behind the existing keys: no new secret, table or poller. (A cloud session cannot write the page; if the owner later wants the Opus report on the page, that needs a new write key = a KEEP item, so it is not in v1.)
- Red only; confusion and coverage findings are **proposals** (`needs-triage`, the inbox decides by Simplicity first: prefer removing), errors and a site that cannot open a screen are `bug` P1.
- Never auto-change difficulty, content or a mission: the engine only proposes.
- Relative thresholds (2x the median) for every confusion signal; absolute only for site and errors.
- Kid privacy first: the only new event is the broken-image `err`; screenshots and numbers never leave the owner's key.
- Out of scope, kept out: new game features, parent-facing analytics beyond this page, tracking beyond these checks.

## Trials: on/off tests of game changes (#1082)
A change can be tried on and off before it is kept, and the session analyzer (G3) measures it. Nothing new is stored or sent: the arm is the local calendar day.
- **Registry** `oren2/trials.json`: one row per trial `{id, issue, start, days, missions, measures, change}`. One trial at a time (windows never overlap), a fixed even length (2-60 days), `missions` = the mission id prefixes the change touches (`story-` for the read gate), the measures named up front from the closed list in `tools/game_health_trials.py` (`first_ok_rate`, `idle_per_q`). A test validates the file.
- **Switch** `TAL_trial('<id>')` (`oren2/trials.js`, the registry is injected by `build_talents.py`): true = the change is on (the shipped behaviour). Inside the window the arms alternate by day (day 0 on, day 1 off); outside it, and for an unknown id, it is on. The first switch is `story-gate` (the read gate of #1075).
- **Result**: when a window is over, `tools/game_health_trials.py` (run by the game-health tick) compares the two arms on the named measures from the private per-mission rows (`rollup.jsonl`, kind `mis`) of the trial's missions only, so the rest of the day's play never dilutes or moves the result. The day of a row is its Israel day (the game's clock); a session that crosses midnight counts in the arm of the day it started. Numbers go only to `HOME/game_health/trials.json`. A trial is concluded once as `keep` (better on a measure, worse on none), `remove` (the reverse) or `unclear` (no difference, mixed, or under 5 sessions in an arm).
- **GitHub**: only `tools/game_health_file.py` writes, from `trial_conclusions.json` = `[{trial, verdict}]` (a registered id and one of three words). The task text is a fixed template with no numbers; it asks to remove the switch and either keep or drop the change. Wiring the filer (with a "filed" mark so a verdict is filed once) is part of G11 (#1226); until then a conclusion waits in the private folder.
- To run another trial: add a row after the previous window ends, wire its switch with `TAL_trial('<id>')`, and later remove the row with the switch.
