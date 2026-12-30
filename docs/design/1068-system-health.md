# System health (#1068): one deterministic job, metrics, thresholds, auto-fix, one red alarm, one 'system OK' card

Written 2026-11-29 01:21 (Israel). Design only: this PR adds no code. Section 9 is the list of build issues.
Rule for everything below: **zero Claude tokens**, **no new data collection from the game**, **no play data or names (#786)**, no LLM step.
Owner asks folded in: "fix even when nobody looks" (section 6), "regression of PRs and of the live flow" (section 7), "measure every component" (section 8).

## 1. What it is

`tools/runner/health.py` plus ONE watchdog step `health_tick` (added to the step list of `watchdog.tick()`, so a failing health step never skips the others, #445).
Every tick it only READS what exists and appends numbers; nothing it reads is new:

| Source (already there) | Used for |
|---|---|
| `ghcache` (issues, PRs with `statusCheckRollup`, `mergeable`, labels, `updatedAt`) | states, ages, CI duration/fails, conflicts, owner-wait |
| `.runs/stats.jsonl` (`start`, `worker_done`, `review_pass`, `review_fix`, `merged`, `blocked`, `parked`, `deploy`, `deployed`, `test_fail`, `red_escalated`, `runner_fix_merge`) via `stats.read_events` | FLOW, QUALITY, per-run times |
| `.runs/watchdog.log`, `runner.log`, `trends.state.json`, `alerts` state | pass times, alarms sent, true/false alarms, auto-fixes |
| `.runs/governor.json`, `usage.json`, `usage_hist.jsonl` | lanes allowed vs busy, usage vs pace, usage per merged PR |
| `budget.py` (`level()`, `.runs/gh_rate.log`, `ghcache` call counts) | GitHub budget and rate-limit waits |
| `.runs/watchdog.beat`, `pass.lock`, `lock_state()`, `control_health` state, `handoff.log`, `pcload` sample | INFRA |
| `owner_q` records, `owner_todo` | OWNER |
| `canary` state, `gh api repos/.../actions/runs` (one call per 10 min, through `ghcache.call`, guarded by `budget.allow("health")`) | canary, CI reruns, deploy success, flaky |
| one `GET` of the live site root (HTTP status + time only) | GAME up |

New files (all under `.runs/health/`, never in the repo, never on GitHub):
- `metrics.jsonl`: one row `{ts, id, v, c}` per metric every 5 min (`c` = g/y/r). Raw kept 7 days (~60 metrics x 288 rows x 7 d, about 6 MB).
- `rollup.jsonl`: one row `{hour, id, p50, p95, min, max, n}` per metric per hour, kept 120 days. All baselines and step detection read this, so history is cheap and never lost when raw rows are pruned.
- `state.json` (per metric: colour, since, action ladder state), `actions.log` (every automatic action, one line), `health.beat` (written at the END of a successful tick), `daily.txt`, `card.json`.
- Backfill: on the first run the job rebuilds hourly rows for the FLOW/THROUGHPUT/QUALITY metrics from the 8 days of `stats.jsonl` and `usage_hist.jsonl` that exist, so baselines (section 7) are usable after day 1 instead of day 8.

GitHub cost: at most 6 REST calls per hour beyond the cache; refused (no call) when `budget.allow("health")` says the budget is under 40% (#1104).

## 2. Thresholds: how they are written

Thresholds live in config.toml `[health]` (one line per metric: `F3 = [yellow, red]`), so tuning follows the config rules (`config.toml` stays the owner's override).
They are INITIAL absolute numbers, chosen from the 26-28 Nov record (about 4 merges/h, issue to merge about 2 h, fix rate 0.25). Rule R-CAL: after 7 days of history a calibration report
(`health.py --calibrate`, read-only) prints for each metric its p75 and p95; the orchestrator updates the config in one PR. Until then absolute numbers decide.
A metric with too little data (`n < 5` in its window) is grey ("no data") and never red.

## 3. Metrics: source, formula, green / yellow / red, and the automatic action

Action classes: **A** = safe deterministic fix (section 6), **E** = automatic express issue, **O** = owner told (only where no A or E path exists). Existing code that already IS the action is named; health calls or observes it and does not re-implement it.

### FLOW
| ID | Metric | Source | Formula | G | Y | R | Action when red |
|---|---|---|---|---|---|---|---|
| F1 | ready wait | ghcache + own first-seen-ready time | oldest age of an open `ready-for-agent` issue not blocked, not in-progress; the clock runs only while it can really start (free lane, not owner/core held, daily budget not used up: #1832, #2712) and only for as many tasks as there are free lanes, in the pass's queue order (#1832: the rest wait their turn) | < 60 min | < 180 | >= 180 | see C1/C2 (same cause list); E |
| F2 | start to PR | stats | median over 24 h from the first start of the cycle to its first `worker_done`; no time from a `worker_done` with `via` = none (a resume, no model ran) or from Codex (no runner start). A cycle ends at the merge, or at a close without a merge that a later start follows (F2-F4, #6573) | < 45 min | < 90 | >= 90 | E (names slowest model/lane) |
| F3 | PR to merge | stats | median from the first `worker_done` after the first start of the cycle to `merged`, without the time the PR waited for the owner (a `waiting` event `owner gate`, or `merge-OK` marked `owner`, until the next start or merge; a wait for the Opus approver or a parent PR still counts: #6372) | < 40 min | < 90 | >= 90 | S1/S2 actions, else E |
| F4 | issue to merge | stats + F1 | median of F1 wait up to the first start of the cycle plus elapsed time from that start to `merged`, without the time the PR waited for the owner (the same wait F3 leaves out: #6372, #3161; a wait for the Opus approver or a parent PR still counts) | < 3 h | < 6 h | >= 6 h | E |
| F5 | time per state | ghcache sampled each tick | minutes spent per state (ready, running, review, blocked, waiting-owner) accumulated per hour; shown as a stacked series; red = oldest age in `blocked` (not owner); not counted: held on purpose (`manual`, `later`, `parked-final`, `owner-merge`, `no-automerge`, or a future Due line, #5078) or behind an open blocker | < 6 h | < 24 h | >= 24 h | A: runner re-evaluates blocked reason (`trends`); else E |
| F6 | review fix rate | stats | reviewer FIX verdicts / reviewer PASS+FIX verdicts, 24 h (>= 5 reviews); a pre-check bounce, a tester FAIL and a repeated verdict of one head are no review (`causes.review_counts`, #2026) | <= 0.25 | <= 0.40 | > 0.40 | E (existing trends rule `FIX_MAX` is this metric: reused, no second alarm) |
| F7 | CI duration | PR `statusCheckRollup` started/completed | median of `tests` check wall time, 24 h | < 10 min | < 18 | >= 18 | E (`test_garden` proposal) |
| F8 | worker time | stats | slowest per-model median of `worker_done - start` for runner workers (a resume with `via` = none is left out, #6573) and measured elapsed time for Codex | < 45 min | < 90 | >= 90 | E |

### THROUGHPUT
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| T1 | merges per hour | stats (`eta.py` rate) | merges in last 6 h / 6, judged only when ready issues >= 3 | >= 2 | >= 1 | < 1 | the `progress_alarm` (#891) already alarms no-progress: health shows its state, no second alarm; E |
| T2 | closed vs created | ghcache | closed minus created issues per day, 3-day sum | >= -3 | >= -9 | < -9 | info only (grey/yellow; never an alarm: the owner files work) |
| T3 | open P0-P2 trend | ghcache | slope of open P0-P2 count over 7 days (issues/day) | <= 0 | <= +5 | > +5 | E: "backlog growing" issue to the orchestrator (grooming/batch) |

### QUALITY
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| Q1 | review PASS share | stats | 1 - F6 | = 1 - F6 | | | shown only |
| Q2 | CI fail rate | PR checks | failed `tests` runs / runs on PRs, 24 h | <= 15% | <= 30% | > 30% | A: rerun failed jobs once per PR, only of its current head (#6547) (exists in the FIX loop); E |
| Q3 | main red minutes | actions runs on `main` | minutes the newest `main` commit has been red | 0 | <= 30 | > 30 or red now > 15 | A: rerun-failed-jobs once; still red: E P0 "main is red" (canary P0 mechanism); regression path (section 7) can propose a revert |
| Q4 | reverts | git log of main | commits with `Revert` in the subject, 7 days | 0 | 1 | >= 2 | E |
| Q5 | reopened issues | ghcache (closed then open again, own seen-closed set; not the by-design titles or the runner's own reopens, marked in stats.jsonl) | count, 7 days | <= 1 | <= 3 | > 3 | E |
| Q6 | flaky tests | actions runs: same SHA, attempt 1 had a failed job or one over its time limit (#2160), a later attempt passed | distinct tests, 7 days | 0 | <= 2 | >= 3 | A: add the test to `oren2/tests/quarantine.txt` (existing mechanism, `test_garden` reads it) in a PR with a showstopper issue; limit: 1 per day; never edits the test |
| Q7 | canary | `canary` state | last 3 canary runs | all pass | 1 fail, recovered | last failed, or none for 3 h | the canary opens its own P0 (exists); health shows it |
| Q8 | deploy success | `deploy` / `deployed` events + deploy workflow | last deploy result | ok | ok after one retry | failed or cancelled | A: rerun the deploy workflow once; E if it fails again |

### CAPACITY
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| C1 | lanes busy vs allowed | `governor.json` + live runs | busy / allowed while ready >= allowed | >= 0.8 | >= 0.5 | < 0.5 for 20 min | this IS the #1067 IDLE rule (live data): health reads its decision, no second computation (but with no free lane now, busy >= allowed, a stored decision is out of date: green, #3574; also green when no ready task can start now, and the C1 line of `health.py --text` names the holders; busy = `lane_count.held`, the runner pass's own count, hand-started runs included); its cause list (cap `max_core`, governor 0, rate limit, held lock, empty queue) is copied into the express issue |
| C2 | idle minutes | usage_hist + ghcache | minutes per 24 h with busy < allowed and ready > 0 | <= 60 | <= 180 | > 180 | E (cause list) |
| C3 | pass.lock hold | `lock_state()` | minutes the current pass holds the lock | <= 3 | <= 10 | > 10 | A: exists (#1067 `pass_lock_tick` ends the pass; own thread, every 30 s, #5374); health logs it as a fixed event |
| C4 | GitHub budget | `budget.py` | level and minutes in `critical` per 24 h | normal | slow | critical > 10 min | exists (#1105 `budget_watch_tick`: one push, files fix 7); health shows it, never alarms twice |
| C5 | usage vs pace | `usage_alarms` output | rules UNDERUSE, IDLE, BEHIND, OVERUSE, STALE (#710) | none | UNDERUSE, BEHIND, PLAN CHANGED | OVERUSE, STALE > 1 h | exists (#710 alarms); A: none needed (governor re-plans every pass); E for UNDERUSE "add ready issues" |
| C6 | usage per merged PR | `usage_hist` + stats | week-% moved in 24 h / merged PRs in 24 h (distinct PRs, not issues: `stats.merged_count`, #3557) | baseline only | > 1.25x baseline | > 1.5x baseline | E (names the model mix) |

### STUCK
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| S1 | silent cloud runs | `remote.py status` data (as #1057) | minutes since last comment/commit of an active run | < 20 | < 45 | >= 45 after nudge and restart | A: exists (#1057: nudge, restart once, then one owner push); health reports "cloud minutes lost to silence" (the #1057 daily line) as a metric, not a second poller |
| S2 | PRs open too long | ghcache | oldest open PR not held for the owner (`no-automerge`/`owner-merge`, a Tier R path, or stacked (#3047) on an open blocker that waits for the owner, #5028; not when the merge guard found the PR rebuilt from main, #5425) | < 4 h | < 12 h | >= 12 h | A: `review_gap_tick` / merge path nudge; E |
| S3 | conflicting PRs | ghcache `mergeable` | PRs DIRTY, minutes since first seen | 0 | >= 1 for < 30 min | >= 1 for >= 30 min | A: exists (`conflicts_tick`, resolve run); E when two rounds failed |
| S4 | blocked age | ghcache | oldest `blocked` issue without `ready-for-human`; not counted: held on purpose (`manual`, `later`, `parked-final`, `owner-merge`, `no-automerge`, or a future Due line, #5078) or behind an open blocker | < 6 h | < 24 h | >= 24 h | E to the orchestrator |

### INFRA
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| I1 | watchdog pass age | `watchdog.beat` | now - beat | < 2 min | < 5 | >= 5 | A: exists (`beatcheck` restarts it once, #365; still stale 15 min later: again + owner push, at most hourly, #5689) |
| I2 | runner pass age | `last_pass_start()` | now - last pass start, only while ready >= 1, no rate-limit skip and no governor 0 held on purpose (budget 0, pace brake, night 0; #3534) | < 15 min | < 30 | >= 30 | A: start one pass through the normal entry (never kill), recorded in pass_start.json (#3534); E |
| I3 | control sessions | `control_health` state, `handoff.log` | alive count; context tokens / `handoff_context_tokens` | 4 alive, < 80% | < 100% | any dead, or over the limit | A: exists (`control_health.restart_gate`, `handoff_auto`) |
| I4 | PC RAM / CPU | `pcload` sample | RAM %, CPU % (and top 3 owners) | < 75 / < 80 | < 90 / < 95 | >= 90 or >= 95 for 10 min | no safe fix (never kill by pattern): E with the top-3 causes from `pcload.causes` |
| I5 | health job | `health.beat` | now - beat | < 10 min | < 15 | >= 15 | dead-man (section 5) |

### OWNER
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| O1 | open questions | `owner_q` | count and oldest age | <= 3 and < 12 h | < 36 h | >= 36 h | O: ONE reminder push per 24 h (the owner is the only path); never counted as a system failure |
| O2 | answer time | `owner_q` | median question to answer, 7 days | < 2 h | < 8 h | >= 8 h | shown only |

### GAME (no play data)
| ID | Metric | Source | Formula | G | Y | R | Action |
|---|---|---|---|---|---|---|---|
| G1 | live site up | one `GET` of the site root | HTTP 200 within 5 s, last 3 probes (every 5 min) | 3/3 | 2/3 | 0/3 | A: rerun the last green deploy workflow once (Q8 mechanism); E P0 if still down; O after 15 min red |
| G2 | deploy age | `deployed` events + main commits touching `oren2/` | minutes a game commit on main is not deployed | < 30 | < 60 | >= 60 | A: dispatch the deploy workflow once |
| G3 | audio coverage | the pregen log line the deploy workflow already writes (the build issue confirms the exact file; if none exists it adds ONE line to the workflow output) | sentences with audio / sentences in missions | 100% | >= 98% | < 98% one pregen after deploy | A: dispatch the pregen workflow once; E |

## 4. Overall colour

Overall = red if any non-grey metric is red; yellow if any yellow; else green. Greens are not listed anywhere except the card's counts ("52 of 54 green").

## 5. Alarms, the card, the daily line, the dead-man

**Only red alarms (one notice, de-duplicated).** Yellow is shown on the card only. A red calls `watchdog.alarm("health:<id>", subject, text)` (the existing `alerts` de-duplication: the same rule + subject at most once per `alert_repeat_minutes`, the next one carries a count). The delivery is ONE console notice (`console_mirror` notice path, #872); until the console can push, the existing phone push path (as #1067). A red that has an action does NOT notify while the action is working: it notifies only when the ladder (section 6) reaches its last step (failed twice, or no path). Back to green is not an alarm; it is folded into the daily line.

**'System OK' card.** `health.json` (at most 10 KB) is pushed through the console state push of #888 part A (`console_state(project='health')`; whichever of #880/#888/this issue lands first creates the push, the others reuse it; no second table). Hebrew, RTL, one main view, no buttons: a big word `הכל תקין` (green) / `יש בעיות` (yellow/red), "52 מתוך 54 תקינים", the red list with the action state of each (`מתקן` / `נפתחה משימה` / `צריך אותך`), the number of self-fixes in 24 h, `עודכן לפני X` and the shared `ישן: אולי המחשב כבוי` after 30 min. If #888 is still held, the daily line (below) ships first and the card follows when the push exists.

**One daily one-paragraph health line**, 08:00 Israel, to the console as an info notice and to `daily.txt`: overall colour; merges per hour and median issue-to-merge vs yesterday; what was FIXED BY ITSELF (N, each with metric and result); what is red now; the "better / worse since yesterday" part (section 7.4); regressions found. No raw play data.

**Dead-man (health silent for 15 min).** The health job cannot watch itself, so the watch sits outside it, in the existing external process: `beatcheck.py` (the Windows scheduled task that already watches `watchdog.beat`) also reads `health.beat`. `health.beat` older than 15 min while `watchdog.beat` is fresh -> ONE alarm per stale beat (orchestrator note + console notice "health job silent", same path as the watchdog alarm); `watchdog.beat` stale -> the existing restart path (#365) runs first, because a dead watchdog explains a silent health job. Second layer: the card shows `ישן` by itself after 30 min without a push (computed in the Worker, so it works with the PC off).

## 6. Self-healing ladder (the owner: "fix even when nobody is looking")

Applies to every red metric (the action column of section 3). Per metric, state in `state.json`:

1. **Red, an A exists**: run it once (one auto-fix per rule per hour, hard limit). Log one line in `actions.log` (`time metric action result`).
2. After `verify_min` (10 min; 30 for slow metrics) look again. Green -> done, counted in the daily line.
3. Still red: ONE retry after 1 hour. Failed again = "failed twice": stop, record, ONE owner notice naming the metric and both attempts; the rule is silent for 24 h unless the metric goes green and red again.
4. **Red, no A exists**: file ONE express issue (label `express`, P1, `pack`), title key `Health: <id> <short cause>`. Search open AND closed first (the `trends.act` rule: open -> comment, closed -> reopen + comment, none -> create; CLAUDE.md "one backlog"). At most 3 new health issues per day (like `trends.NEW_PER_DAY`); the body carries the numbers, the cause list and the evidence, never play data. The owner is told only if it cannot be filed.
5. **Never** (tested): force push, bypassing a check or a gate, killing a process by name pattern (only a pid read from `pass.lock`, as #1067), editing settings or permissions, merging a Tier R PR, merging anything at all (only the runner merges, #636), touching `oren2/` code, writing to `main`.

Known A actions (all exist or use an existing mechanism): end a pass holding the lock (#1067), resync/resolve a DIRTY PR (`conflicts_tick`), nudge then restart a silent cloud run (#1057), restart a dead control session (`control_health`), restart the watchdog (`beatcheck`), rerun a failed `main`/PR job once, rerun a cancelled or failed deploy once, dispatch pregen, quarantine a flaky test (PR + showstopper issue). New code is only the ladder, the logging, the limits and the calls that are missing (the last four).

## 7. Regression detection

Three layers, one shared engine (`health_regress.py`, pure functions on `rollup.jsonl`).

### 7.1 Before merge: CI benchmark for infra PRs
`tools/runner/bench.py` runs on fixed inputs (fixtures in `tools/runner/testdata/`, `fakegh`, no network): (a) one runner pass over a fixed queue (time), (b) gh/GraphQL calls counted by the fake in that pass, (c) lock hold time of the same pass, (d) one `watchdog.tick()` over fake steps (time), (e) peak RSS (`resource.getrusage`), (f) the tests workflow time (from `times.tsv`). A CI job on PRs that touch `tools/runner/**` runs it on `main` and on the PR head, 3 times each (time and memory: the median of the 3; every run is in the job log), and compares. Flag = a PR comment + yellow check at +25% (and above an absolute floor); fail = the check fails at +60%, or calls-per-pass > +10% (that number is deterministic, so no noise margin). An orchestrator may add the label `bench-ok` with a one-line reason to pass a justified increase; the PR comment names the metric and both numbers. No LLM.

### 7.2 After merge: step change matched to PRs
Every hour, for each metric with >= 24 h of rollup: B = median of the 24 h before time t, A = median of the 3 h after t; t is the change point that minimises the squared error of a two-level fit over the last 12 h. A step = worse by more than `max(25%, 3 x MAD(B))` in two consecutive hourly checks. Matching: the infra PRs merged in `[t - 1 h, t + 30 min]`, ranked first by relevance (a path-to-metric map in code, e.g. `ghcache.py`/`budget.py` -> C4, F-calls; `runner.py` -> F*, C*; `watchdog.py` -> I*, S*; `merge.py` -> F3, Q*), then by closeness to t. Several equally relevant PRs -> no single suspect: the issue lists all, blames none. Output: ONE neutral issue `Health regression: <id>` (numbers, change time, the suspect list, `express` only when the metric is red), searched open/closed first as in section 6.

**Revert: use /undo** (#3377). The automatic revert PR (H12) was removed: it never opened a PR; the review gate and /undo cover the same failure. A step that matches ONE suspect stays a neutral issue naming the PR.

### 7.3 Live infra flow: drift with no PR needed
Every hour each FLOW / THROUGHPUT / QUALITY / CAPACITY / STUCK metric (last 1 h and last 6 h median) is compared with its own baselines: the same hour of day on the last 5 days (when >= 3 days exist) and the rolling 7-day median. Drift = worse than BOTH by more than `max(25%, 3 x MAD)` for 2 consecutive hours. C4 has a floor of 10 min, its red line, for drift and step (#2162): its baseline is 0, so one 5-min tick in critical would count. Each drift names the likely cause, first match wins:
1. a PR merged in the window whose paths map to the metric -> `PR #n` (feeds 7.2);
2. a config change: the job stores a hash of `config.toml` and the governor inputs (`max_core`, lanes, `express_lanes`, stops) each tick -> `config: <key> changed`;
3. an outside change: GitHub budget level changed (C4), `usage.json` plan changed (#710 PLAN CHANGED), the `model:` label mix changed (#717 `models_data`), or worker time per model rose with unchanged PR size (stats carries lines/files) -> `outside: budget | plan | model mix | model speed`;
4. load: PC RAM/CPU high or busy lanes up (I4, C1) -> `load`;
5. else `unknown`.
The drift goes through the same ladder (section 6): a known A when one maps, else the neutral/express issue with the cause line. A drift is not an owner alarm.

### 7.4 Daily and weekly lines
Daily (inside the health line): `Worse: <metric +n%> ...; Better: <metric -n%> ...` for the 5 largest moves versus yesterday's same-hour medians; `Same` if none passes the threshold. As built (#1224): the line is in Hebrew (the owner reads it) and compares the median of the last 24 h with the 24 h before (one window, steadier than per-hour medians).

## 8. Scorecard per component (v1 = what can be measured deterministically today)

One row per component, each with history, a 7-day baseline and its own G/Y/R (worst of its measures; arrow = vs 7 days). The weekly line (Sunday, with the daily line) is `Component worse: ...; better: ...` (built in Hebrew, #1224). Measures marked **gap** have no deterministic source today; they are NOT guessed: the gap issue (H13) adds one event line from the existing watchdog `tell()` / answers paths, and anything that needs judging (for example "routing errors, wrong issue or role") stays out (no LLM step).

| Component | Measures (source) | Gap |
|---|---|---|
| Orchestrator | restarts and context size (`handoff.log`, `control_health`); notes sent to it and time to its next sign of life (watchdog `tell` log + hc status); usage per day (`usage_entities`) | requests handled, request to action time (needs the event line, H13); routing errors (needs judging: out) |
| Inspector | owner questions answered and answer time (`owner_q`); issues filed per owner report (ghcache, titles `Owner report`); restarts; usage share (`usage_entities`) | mistakes caught by others (judging: out) |
| Inbox | issues created and `needs-triage` to labelled time (ghcache first-seen); duplicates closed as duplicate (labels/`wontfix` reason); `needs-info` rework count | none |
| Executor | tasks and time per task (`executor_queue` table, #863); first-verify PASS (the `review_pass` ratio for its issues); usage per task | corrections found by verify (needs the event line) |
| Runner | passes/h, pass time, starts, stuck/parked runs (`parked`, `blocked` events), merge failures by cause (`trends` reason keys), lock hold (C3) | none |
| Watchdog | loop time (new: tick duration, one number written by `tick()`), alarms sent (alerts state), auto-fixes done/failed (`actions.log`), restarts (`beatcheck.log`); true vs false alarms = alarms that were green again within 10 min | none |
| Governor | lanes allowed vs used (C1), forecast vs real usage (`usage_hist` vs the plan), cuts and raises (`decision_line` history) | none |
| Cloud workers | time to PR (F2), silent minutes (S1), restarts (#1057), review rounds (F6), usage per merged PR (C6) | none |
| Reviewers / testers | verdict counts (stats), fix-request rate (F6), bugs that escaped to main later (Q3/Q4 events matched to the PR that merged just before) | none |
| Merge path / CI / canary / deploy | queue time (F3), CI minutes and fails (F7, Q2), flaky (Q6), canary (Q7), deploy success (Q8) | none |
| GitHub budget | calls per hour per component (`gh_rate.log`, `ghcache` counts), rate-limit hits (C4) | none |
| PC | RAM/CPU per component (`pcload`; the 28 Nov executor table is the first baseline) | none |

## 9. Build issues (small, each with Blocked by; to be filed by the orchestrator with the duplicate check)

Lane `pack`, all under `tools/runner/` + tests (no core file). Each names its test in an existing suite (`tools/runner/test_*.py`) or one new `test_health*.py`; every new suite gets a budget line (#187) only if it is in `oren2/tests` (these are Python, so no budget line needed).
Model proposal (the orchestrator proceeds unless the owner objects): `sonnet` for all except H8 to H12 (`opus`, effort high: statistics, card).

| # | Issue | Content | Blocked by | Tests |
|---|---|---|---|---|
| H1 | Health core | `health.py`: metric registry, `metrics.jsonl` + hourly `rollup.jsonl`, retention, backfill from `stats.jsonl`/`usage_hist`, `[health]` config, `health_tick` step, `health.beat`, `python3 tools/runner/health.py --text` | none | store/rollup/retention on fakes; one failing collector never stops the others |
| H2 | FLOW + THROUGHPUT collectors | F1-F8, T1-T3 with thresholds and colours | H1 | each metric on a fixed event fixture: G/Y/R boundaries, grey with no data |
| H3 | QUALITY + OWNER + GAME collectors | Q1-Q8, O1-O2, G1-G3 (one Actions-runs read per 10 min, site probe, budget guard) | H1 | fake gh + fake HTTP: boundaries; no call when budget low |
| H4 | CAPACITY + STUCK + INFRA collectors | C1-C6, S1-S4, I1-I4 reading the existing states (no recomputation of IDLE/#710/#1057 rules) | H1 | boundaries; reuses the existing decisions (a test asserts no second alarm) |
| H5 | Red alarm + dead-man | red -> one de-duplicated console notice (no notice while an action is working), `beatcheck` reads `health.beat` (15 min), second-layer stale in the card | H2 | one alarm per red per `alert_repeat_minutes`; silent health job alarms once; dead watchdog takes the #365 path first |
| H6 | Self-healing ladder | A/E/O ladder, 1 per rule per hour, failed-twice stop and owner notice, `actions.log`, express-issue filer (search open+closed, 3/day cap), the "never" list | H5 | ladder on fakes: success, retry, failed twice, no-A -> issue, cap, never-list (static check of the code for forbidden calls) |
| H7 | Missing A actions | rerun failed jobs once (Q3, Q2), rerun deploy once (Q8, G1), dispatch pregen (G3), quarantine PR for a flaky test (Q6), start one runner pass (I2); the existing ones are only wired into the ladder | H6, H3 | each action on fake gh: once per hour, logged, never on a Tier R path |
| H8 | 'System OK' card + daily health line | `card.json` (<= 10 KB), push through the #888/#880 shared state push, Hebrew RTL card at 390x844 and 1366x768, 08:00 daily line, auto-fix list | H5, H6, #888 Part A (shared push; the daily line may ship first) | worker.test.js payload + stale line; test_console size limit; the daily line text on fixtures |
| H9 | Live drift + cause | section 7.3: hourly baselines (same hour 5 days, rolling 7 days), 2-hour rule, the cause list, config hash | H2, H3, H4 (needs history; backfill of H1 covers FLOW/QUALITY) | synthetic series: step, spike (no alarm), slow drift; cause picked for each of the 5 cases |
| H10 | Post-merge step change | section 7.2: change point, PR matching by path map, neutral issue, daily better/worse line | H9 | series + PR fixtures: single suspect, several suspects (no blame), no suspect |
| H11 | CI benchmark for infra PRs | section 7.1: `bench.py`, workflow job, comment/flag/fail thresholds, `bench-ok` label | none (uses `fakegh`) | bench on a fixture is deterministic (calls per pass exact); a seeded slowdown fails the check |
| H12 | (removed, #3377) | revert: use /undo | - | - |
| H13 | Scorecard + weekly line + role event line | section 8 table as data, the weekly "component worse/better" line, ONE event line from the existing `tell()`/answers paths for the gaps | H2, H3, H4 | each component's colour on fixtures; weekly line text |
| H14 | Doc and HOWTO | FLOW.md section "System health" (what is measured, thresholds file, how to read the card), HOWTO.md Hebrew lines: the card and what `ישן` means; no owner step | H8 | docs check in CI (links, no play data words) |

Order for the first day of work: H1, then H2/H3/H4/H11 in parallel, then H5, H6, H7, then H8-H10, H12, H13, H14.

## 10. How the folded-in issues are used (no duplicates)

- **#710 usage alarms (closed, PR #771)**: stays as is. Its rules (UNDERUSE, IDLE, BEHIND, OVERUSE, STALE, PLAN CHANGED) become metric C5; health reads `usage_alarms` output and shows it, the alarm is sent once, by #710's own path.
- **#1057 silent cloud worker (closed, PR #1064)**: its nudge, restart and owner push ARE the A action of S1. Health adds only the number "cloud minutes lost to silence" (the daily line #1057 asked for) as a metric and reuses `dead_minutes` (#841).
- **#1067 stall self-heal (closed, PR #1071)**: the `pass_lock_tick` kill is the A action of C3; its live-data IDLE rule is C1. Health logs the kill in `actions.log` and does not recompute IDLE.
- **#949 topics table and from-X-to-Y view (open, PR #1173)**: a different feature (what merged, grouped by topic). Health shares nothing but the rule that data comes from the local cache; the merge range code of #949 is reused by H10 to list PRs merged in a window if #949 has landed (else H10 reads `stats.jsonl`/`git log`). Not built here.
- **#888 status card per project (open, held for the owner's Part B decision)**: only its Part A (the per-project state push to D1 `console_state`) is shared. The health card is one more `project` row on that push. H8 does not need Part B (the Worker writing answer records, Tier R). #888 stays untouched.
- Also reused, not duplicated: #155 `trends` (F6, repeated blocked reasons, open-issue-without-P alarm), #365 `beatcheck` (extended by H5), #538 `canary` (Q7), #890 `control_health` (I3), #891 `progress_alarm` (T1), #1104/#1105 budget guard and watch (C4), #924 `handoff_auto` (I3), #187 `test_garden` and `quarantine.txt` (Q6, F7), #844 alarm de-duplication (section 5).

## 11. Decisions made here (the owner can override; none is a KEEP item)

- Zero GitHub calls beyond the cache except at most 6 REST calls per hour behind the budget guard; no new poller process.
- Thresholds start absolute and are recalibrated by R-CAL after 7 days (config PR by the orchestrator).
- Yellow never alarms; only red does, and only at the END of the ladder.
- The health job never merges, never deploys by itself except re-running an existing deploy workflow once, and never touches `oren2/`.
- Scorecard v1 has no judged measures (no LLM); the unmeasurable ones are listed as gaps with the one event line that would close them (H13).
- Out of scope, kept out: any LLM step, new data collection from the game, play data or names anywhere (#786).
