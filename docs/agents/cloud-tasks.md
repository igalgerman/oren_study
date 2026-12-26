# Cloud scheduled tasks (#289)

The AI observer (#203) and the nightly retro (#219) run as Claude Code **cloud scheduled tasks** (claude.ai, the subscription;
never the paid API, never `claude -p` on the PC). Config: `ai_observer_where = "cloud"`, `retro_where = "cloud"`
(`tools/runner/config.toml`; `"local"` = the old headless run on the PC). The PC watchdog only relays (no LLM there):
- `ai_observer.relay`: every 5 min it reads the newest comment on the open issue labelled `ai-observer` ('AI observer (cloud)')
  and sends new `OBSERVER:` lines to the orchestrator (6 h repeat filter, never to the owner questions, #899). Silent 3 h -> one note.
- `nightly.cloud_retro`: from `retro_hour` on it looks for the day's comment (`Daily retro <date>`) on the standing issue `Daily retro` (#4313) and writes the inspector handoff
  (`inspector_handoff`, outside the repo) and the ORCHESTRATOR.md handoff PR. None 2 h after `retro_hour` -> one note.
- #525 (the triggers never ran, 27 Nov): no trigger-made observer comment for 3 h -> nothing for the owner when the reason is known
  (governor week stop, the fallback ran). Else ONE owner to-do item (#895) and, until that list exists, an owner push notice:
  'cloud AI observer silent since HH:MM - log in again (/login) or check claude.ai/code -> Scheduled', at most every 24 h,
  never through `owner_q` (#899). Until one trigger-made comment is seen, the watchdog itself starts the AI observer prompt below (every `ai_observer_period_h` = 3 h) as a
  cloud job (`remote.launch`, window `cloud-observer`, no runner lane), and the retro prompt once a day when no
  day's retro comment exists 2 h after `retro_hour` (window `cloud-retro`). A fallback run starts its comment body
  with the line `<!-- fallback #525 -->`, so it never counts as proof that the trigger works.

#857 (Actions clock): removed in #1218 (it always failed with no secrets and duplicated the claude.ai schedule); the observer and retro run from their claude.ai scheduled tasks.
The PC fallback above starts only after 1.5 x `ai_observer_period_h` (config.toml, 3 h since #1265 -> 4.5 h; also the silence note and owner item) without an observer comment on #528, and never while the runner is frozen. It starts at most once per `ai_observer_period_h` (#1331; it was hourly).

The scheduled cloud tasks (AI observer, retro) stay on INFRA (#793): they start in the INFRA checkout, never GAME.

Two scheduled tasks (fresh session per run, created once; manage them at claude.ai/code -> Scheduled):
- `Oren AI observer`: every 3 hours (`ai_observer_period_h`, #1265; owner sets the schedule, one to-do item; after the unfreeze steps restore the observer settings). Prompt: "Follow docs/agents/cloud-tasks.md, section AI observer, in igalgerman/oren_study."
- `Oren nightly retro`: daily 22:41 Asia/Jerusalem (before `retro_hour` 23). Prompt: "... section Nightly retro ...".
Created 26 Nov 2026 (#289): `trig_012s8RwkxkTSzHi477fGm8dh` (observer, minute :06) and `trig_01CjmG4AQo5TZt2EZ8S18F7f` (retro);
no push/e-mail notifications (the watchdog relays). Each one stops at once while this file is not on main.

In a cloud session `gh` has no GraphQL: use the REST API only (`gh api repos/igalgerman/oren_study/...`). Work in a checkout
of igalgerman/oren_study (`git clone https://github.com/igalgerman/oren_study` when the working directory has none) and read
this file from `main`. If this file is not on main: stop at once.

## PC silence alarm (#866)
The PC pushes its state to the owner console (D1 `console_state`) at least every 10 min while the factory works, so the newest push time is its beat. The console worker answers
`GET|POST https://sw-factory.pages.dev/api/console/pc-watch` (header `x-console-key` = the console WATCH key `CONSOLE_WATCH_KEY`, no body; the READ key gets 403 here; an agent makes the key with `python3 tools/console_key.py CONSOLE_WATCH_KEY`, never printed, #5728; if the site already has it as a secret of its own, that one wins, #3503): it reads that beat and returns `{"action":"send"|"back"|"no","age_min":N}`.
- `send`: the PC pushed nothing for 30 min -> ONE `pcwatch-silent` notice on the console page and one web push per device (the push has no text; the notice says it). Nothing more inside the episode, however long it lasts.
- `back`: the PC pushed again after a `send` -> ONE `pcwatch-back` notice and one push. Then it is quiet until the next 30 min silence.
- `no`: fresh beat, no push ever seen yet, or already told. Never an owner question (#899); it only tells him.
It does not care WHY the PC is silent: off, asleep, restarted and nobody signed in (9 Dec 2026: a Windows Update restart at 01:29, nobody signed in until 13:16), or a dead watchdog.
The decision is `conPcSilence` in `tools/console/console_part.js` (one pure function, fake clock in `tools/console/tests/api.test.js`); the episode record is the notice row itself, no new table, no new service.
Any clock outside the PC can call it. A cloud scheduled task calls it as one step with NO key header: the key is a network secret of the cloud environment (host `sw-factory.pages.dev`, the console's own site since #3730/#3733; header `x-console-key`, value = the console WATCH key (never the read key); same way as the log key, docs/agents/remote.md) and the proxy adds it. It is never an environment variable.
`curl -s -o /dev/null -w '%{http_code}' -X POST https://sw-factory.pages.dev/api/console/pc-watch` prints 200 = checked (the notice, if any, went out by itself), 403 = no key yet: skip silently, post nothing, ask nothing (the owner to-do card is the reminder). Any other code: skip, one line in the run's own notes.
The server too (#5520): after the factory moves, the server's watchdog is what pushes, so this is its down alarm, and it needs no machine of ours. The fast clock is the free Cloudflare cron Worker `factory-clock` (`tools/console/clock_worker.js`, every 5 min, its own key `CONSOLE_CLOCK_KEY`), set up once by the owner with `tools/owner_scripts/5520_cloud_clock.py`; until then the observer is the only clock.
The AI observer run above does this as its first step; the worst delay between the 30 min silence and the notice is then one observer period (3 h today, `ai_observer_period_h`). A scheduled task cannot run more often than hourly, so the observer alone cannot reach 30 min; only the Worker above can, once installed (#2482 retired the GitHub cron); an hourly task of its own costs paid usage = an owner money item, not decided here.
Drill (#866 Acceptance 'Live'): once the owner saved the secret (to-do card) and the route is deployed, the first observer run that meets a beat older than 30 min must answer 200 and show the `pcwatch-silent` notice; post the result as one line on #866. A 403 there can also be the proxy refusing the path, not a missing key: the drill is what tells them apart.
Test: `tools/console/tests/api.test.js` ('pc-watch'); the push line the phone shows for it is the neutral console line of `oren2/cf/public/sw.js` (a neutral line, no word about a question), the notice says what happened.

## Play log (#715, #1567)
Run `python3 tools/runner/logkey_check.py` first. The read-only log key is a network secret of the cloud environment (see docs/agents/remote.md): the proxy adds the `x-admin-key` header. Keep `LOG_READ_KEY` out of the session environment and send no key header. Read the log with
`python3 tools/playlog.py day <date> --by <worker|review|tester|retro|other>` (what started the read, #5974; the retro says `--by retro`) or `curl https://oren-game.pages.dev/api/log/summary?days=1`. Never ask for the key. If the check prints
`cloud log key missing`, go on without the log. Post aggregates only (counts, ids, times), never raw events or kid answers.

## AI observer
You are the AI OBSERVER of the Oren study automatic flow: a read-only auditor. Change NOTHING except the one comment below.
Exception (#866): the one pc-watch POST of the first step below is allowed; it is the only other write.
Rules: FLOW.md, ORCHESTRATOR.md, docs/agents/triage-labels.md. Labels: `ready-for-human` = the owner must answer;
`blocked` + `needs-orchestrator` = the orchestrator handles it; `in-progress` = a lane runs it; `later` = held only when the owner asks (#652).
Play log (optional): the same "Play log" section applies; one aggregate line at most, never the key.
First (#866, section 'PC silence alarm'): run the one `curl` of that section (no key header; 403 = skip silently). This one POST is the ONLY write you may make besides the comment below: it tells the owner by itself, post nothing about it.
Check, with a few REST calls only:
1. Open issues (`gh api 'repos/igalgerman/oren_study/issues?state=open&per_page=100'`): labels that contradict each other or
   the `Blocked by: #n` lines; in-progress with no runner comment for hours; an owner-lane issue an agent could do.
2. Open PRs (`.../pulls?state=open`) and their comments: red checks nobody fixes, `VERDICT: PASS` but not merging, PRs not moving.
3. The runner's own comments (`Runner: ...`, `RESULT:`, `QUESTION:`): stuck runs, a QUESTION nobody relays, DONE with no PR.
Then post ONE comment on the open issue labelled `ai-observer` (create it once if missing: title `AI observer (cloud)`,
label `ai-observer`): at most 5 lines, each exactly
`OBSERVER: <what is wrong, with #n> -> <the fix, who does it (orchestrator / worker / owner)>`
or the single line `no problems`. "owner" only when it is truly his decision. Nothing else in that comment, except the runner fallback's first line `<!-- fallback #525 -->` (the fallback marker).
Skip what a rule already owns (a watchdog, checker or alarm that already reports it). Read the retro `ANSWER <n>: #<issue>` / `ANSWER <n>: declined: <reason>` lines (comments on the retro issues, ORCHESTRATOR.md) and do not report an item again that they answered; a finding that stays unchanged is escalated by `tools/runner/observer_streak.py` (#3759: 3 of the last 4 rounds, a comment on the named item, at most 3 a day), not by repeating it louder.

## Nightly retro
Play data never goes to GitHub (#786): post only conclusion lines, no play numbers, answers, minutes or kid words.
You are the NIGHTLY RETRO of the Oren study flow for today (Asia/Jerusalem date). Read-only except the one issue below.
Follow docs/agents/skills/retro.md for the DAY (today's issues, PRs, runner/reviewer comments, `Deploy failed`/canary issues,
the `ai-observer` issue comments), then docs/agents/skills/handoff.md for the two handoffs. Every proposal points to a concrete
moment (an issue/PR #n, a comment time HH:MM); no evidence -> leave it out. Play log: read today's with the section "Play log"
above (summary endpoint or `tools/playlog.py` with `--by retro`, using the proxy key) and end the issue
body with `PLAYLOG: HTTP <status>, <n> sessions` (status code and session count only, never the key or raw events).
#4313: there is ONE standing issue `Daily retro` (labels `retro`, `P2`, never closed); each day's report is a COMMENT on it, never a new issue. Write the report below to a file
(first line `<!-- retro-day <date> -->`, then `Daily retro <date>`) and post it with `python3 tools/runner/nightly.py post-retro <date> <file>` (REST only; it creates the standing issue when missing,
does nothing when the day's comment exists, and drops every RETRO line that an open or closed issue already covers, the 60%-word-overlap check). Do not use `gh issue create`.
The report is exactly this body:
```
Nightly retro (cloud scheduled task, #289). Nothing was applied: the orchestrator turns the accepted ones into tickets.

SYMPTOM: <symptom of last night's retro> | NOW: gone|still there | COUNT: <last night> -> <now>
(#1826: first, one SYMPTOM line per RETRO line of the previous day's report on `Daily retro`, counts only (issues, PRs, alarms), never play data; gone = count 0; `python3 tools/runner/retro_answers.py` helpers build the line). #3338: keep a SYMPTOM line (name = the RETRO text, same words) for EVERY RETRO line whose `ANSWER n: #ticket` fix is still watched, not for one night only: until two nights are counted after the ticket closed (its fix merged). `python3 tools/runner/close_by_symptom.py` helpers (`watched`) list them; a symptom already judged (gone / better / still there + reopened) gets no line. Gone = count 0, better = lower than when filed, still there = not lower; the PC watchdog's nightly relay (not this cloud session) reopens a fix that is still there on both nights, once (the cloud session only writes the lines). #4817: a symptom about dirty PRs with no resolve run counts ONLY the PRs that are not held on purpose: run `python3 tools/runner/nightly.py dirty-prs` and take the count from its `DIRTY PRs with no resolve run (symptom, #4817): N` line (a dirty PR is not counted only while its `.runs/conflict_skips.json` line is one of #5430's two reasons, waiting out the 3 hours or the owner's no / not now, or while its issue is parked (`manual` / `later`); an owner label alone does not hold it, so with no file every labelled PR counts unless its issue is parked); copy its `DIRTY PRs held on purpose (not counted): ...` line under the SYMPTOM lines as it is (PR numbers and reasons only).
RETRO: <proposal, one line> | EVIDENCE: <#n / HH:MM>
(at most 3 RETRO lines, most valuable first; fewer or none is fine, #3761. The PC step that posts the report keeps only the first 3)
HANDOFF-INSPECTOR:
<short handoff for the next inspector session: state, open threads, what to watch>
HANDOFF-ORCHESTRATOR:
<short handoff for the next orchestrator session: state, open threads, what to do first>
```

## Game retro
(#2434, owner decision 5 Dec: A) NOT a claude.ai scheduled task: a session cannot create one (the API refuses with 401) and the cloud has no play-log key. The watchdog
(`tools/runner/game_retro.py`, step `game_retro_tick`) starts ONE headless read-only Opus run (effort medium) on the PC at 23:30 Asia/Jerusalem, after the Factory retro.
The run reads the private play summaries (`python3 tools/playlog.py day <date> --by retro`, play-review skill) and the FULL report goes ONLY to the private drop `game-retro-<date>`
(`tools/runner/dot_drop.py`, needs DROP_WRITE_KEY in the watchdog's environment), readable by the inspector with the Dot read key; the same report is saved under the private `HOME/reports/` (outside the repo). No GitHub issue for the report itself, no Slack with data (play data never goes to GitHub, #786).
The report ends with at most 3 closed-form lines `ACTION: <check id> | <area id> | <kind>`; Python (`game_health_file.file_report`, #3305) files each valid line as a neutral task through `tools/file.py` (duplicate check, at most 3 new issues a day shared with the game-health red filer); a line that does not fit the closed lists is dropped and never reaches GitHub; no ACTION line = nothing filed. A failed run is retried every 6 h.
No report in the drop 26 h after the last report's 23:30 slot (or after the watchdog first saw the step; never while a run is going) = a watchdog alarm `GAME-RETRO-IDLE` to the orchestrator/inspector (never the owner).
Evidence of a run: the watchdog.log line `game retro <date>: the report is in the private drop game-retro-<date>` and `tools/runner/.runs/game_retro.json` (`last_drop`, `last_date`).
The weekly game health (#1851) runs the same way, see the next section.

## Game health weekly
(#1851, owner decision 5 Dec: A) NOT a claude.ai scheduled task, no GitHub issue for the report. The watchdog (`tools/runner/game_health_weekly.py`, step `game_health_weekly_tick`) starts ONE headless
read-only Opus run (effort high, a fresh session) on the PC every Sunday 20:30 Asia/Jerusalem; this section is its prompt (the design is `docs/design/1069-game-health.md` section 9).
The FULL report goes ONLY to the private drop `game-health-<date>` (`tools/runner/dot_drop.py`, needs DROP_WRITE_KEY in the watchdog's environment) and to the private `HOME/reports/` (outside the repo). Play data never goes to GitHub (#786). Its ACTION lines (step 5) are filed by Python (#3305).
A failed run is retried every 6 h. No report in the drop by Monday 12:00 = ONE alarm `GAME-HEALTH-WEEKLY-MISSING` to the orchestrator/inspector (never the owner, #899); a week with a report sends no 'silent' note.
Evidence of a run: the watchdog.log line `game health weekly <week>: the report is in the private drop game-health-<date>` and the runner state file `game_health_weekly.json` in `.runs` (`last_drop`, `last_date`).
You are the WEEKLY GAME-HEALTH VERIFIER of the study game. Read-only: never edit, merge, label, close or open anything. Say 'the kid', never the real name.
1. Read the weekly page json the health step wrote on this PC: `~/.oren/game_health/page.json` (the Read tool; the private folder, outside the repo). Take every red or yellow check and every flagged session in it.
2. For each flag read its raw events (`python3 tools/playlog.py day <date> --all --by retro`, the private play log) and answer ONE question per flag: is this a real problem in the game,
   or an artefact (a test device, a parent playing, a sleeping tab)? Answer `confirmed` or `dismissed`.
3. Your output is the report: English, with details allowed (it goes only to the private drop), and ONE paragraph of Hebrew for the owner with no numbers (the #1172 / #784 shape: findings,
   recommendation).
4. Include exactly ONE line, on its own line:
   `RESULT: GAME HEALTH <ISO week, e.g. 2026-W49> confirmed: <ids>; dismissed: <ids>`
   Ids only: a check id (`E1`) or `check/area` (`E1/sHome`), separated by `, `; the word `none` for an empty list. Never a number, a percentage, a time, a session id,
   a family id, a word the kid said or a sentence: the PC tells ONLY this line to the orchestrator and flags any line that is not ids only.
5. Only a confirmed RED flag gets a task: after the RESULT line, at most 3 lines, each on its own line, ids only: `ACTION: <check id> | <area id> | <kind>` (kind from the closed list of `tools/game_health_file.py`; the area id is an id of the game's `universe.json`). Never a number, a sentence or a word of the kid: Python files each valid line as a neutral task (duplicate check, 3 a day shared) and drops any other line. A confirmed yellow flag stays on the weekly page and gets no ACTION line. Nothing else.

## Report registry (#2435)
`tools/runner/reports.toml` lists every scheduled report: period, producer proof (issue title or file + age), the consumer (owner of the action) and the consumer proof (issue closed, answer lines, or a read marker). The watchdog step `report_registry_tick` checks both; a miss = ONE alarm per report and period through `alerts.raise_alarm` (orchestrator / inspector; a watchdog finding never becomes an owner question), never Telegram. `pending = "#n"` lists a report whose job is not built yet (`game_health_weekly`, #1851: PC-side runner job per the owner decision of 5 Dec); the PC-side jobs write `last_drop` into their `.runs/*.json`. After acting on a marker report the consumer runs `python3 tools/runner/report_registry.py read <name>`. A new scheduled report gets its block in the same PR. Generalizes `GAME-RETRO-IDLE` / `GAME-RETRO-ANSWERS`.

## Where things go (#956)
File issues, PRs and questions with `python3 tools/file.py issue|pr|question` (the registry `projects.toml` decides the repo). Never raw `gh issue create -R`.

## Usage review (#1483)
Started by the watchdog (`tools/runner/usage_review.py`, no scheduled task to create): ONE Opus-medium cloud agent, first run 2026-12-03 09:00, then every 7 days (config `usage_review*`). The agent files at most one owner question with `tools/file.py question` (Hebrew), opens the issue `Usage review <date>` with `tools/file.py issue` (label P2; SUMMARY lines, one COST line, at most one `QUESTION: #n`) and posts a plain-Hebrew owner report comment (#784). The watchdog relays the summary once and sends the report to the inspector. No issue 6 h after a launch = a watchdog alarm (#844) and ONE retry launch; after that only an alarm until the next run. Files nothing else without the owner's yes: the prompt says so with the self-managed switch off and on (`owner-asks.md`), though by CLAUDE.md 'Self-managed' filing is the agents' decision.

## Console push keys (#3424)
Adding a web-push subscription (`POST /api/console/push-subscribe`) takes its OWN door: the owner's login session (his phone) or the dedicated `CONSOLE_SUBSCRIBE_KEY` (header `x-console-key`, an agent makes it with `python3 tools/console_key.py CONSOLE_SUBSCRIBE_KEY`, never printed, #5728; a Pages secret of the same name wins). The console READ key is refused. A push goes to at most 20 subscriptions: the owner's session ones first (newest first), key-made ones after, so junk can never push him out of the limit. Test: `tools/console/tests/api.test.js` ('push #3424'), `tools/test_owner_script_3424.py`.
