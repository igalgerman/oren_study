# Cloud scheduled tasks (#289)

The AI observer (#203) and the nightly retro (#219) run as Claude Code **cloud scheduled tasks** (claude.ai, the subscription;
never the paid API, never `claude -p` on the PC). Config: `ai_observer_where = "cloud"`, `retro_where = "cloud"`
(`tools/runner/config.toml`; `"local"` = the old headless run on the PC). The PC watchdog only relays (no LLM there):
- `ai_observer.relay`: every 5 min it reads the newest comment on the open issue labelled `ai-observer` ('AI observer (cloud)')
  and sends new `OBSERVER:` lines to the orchestrator (6 h repeat filter, never to the owner questions, #899). Silent 3 h -> one note.
- `nightly.cloud_retro`: from `retro_hour` on it looks for the issue `Daily retro <date>` and writes the inspector handoff
  (`inspector_handoff`, outside the repo) and the ORCHESTRATOR.md handoff PR. None 2 h after `retro_hour` -> one note.
- #525 (the triggers never ran, 27 Nov): no trigger-made observer comment for 3 h -> nothing for the owner when the reason is known
  (governor week stop, the fallback ran). Else ONE owner to-do item (#895) and, until that list exists, an owner push notice:
  'cloud AI observer silent since HH:MM - log in again (/login) or check claude.ai/code -> Scheduled', at most every 24 h,
  never through `owner_q` (#899). Until one trigger-made comment is seen, the watchdog itself starts the AI observer prompt below every hour as a
  cloud job (`remote.launch`, window `cloud-observer`, no runner lane), and the retro prompt once a day when no
  `Daily retro <date>` exists 2 h after `retro_hour` (window `cloud-retro`). A fallback run starts its comment / issue body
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

## Play log (#715, #1567)
Run `python3 tools/runner/logkey_check.py` first. The read-only log key is a network secret of the cloud environment (see docs/agents/remote.md): the proxy adds it, so send no key header. Read the log with
`python3 tools/playlog.py day <date>` or `curl https://oren-game.pages.dev/api/log/summary?days=1`. Never ask for the key. If the check prints
`cloud log key missing`, go on without the log. Post aggregates only (counts, ids, times), never raw events or kid answers.

## AI observer
You are the AI OBSERVER of the Oren study automatic flow: a read-only auditor. Change NOTHING except the one comment below.
Rules: FLOW.md, ORCHESTRATOR.md, docs/agents/triage-labels.md. Labels: `ready-for-human` = the owner must answer;
`blocked` + `needs-orchestrator` = the orchestrator handles it; `in-progress` = a lane runs it; `later` = held only when the owner asks (#652).
Play log (optional): the same "Play log" section applies; one aggregate line at most, never the key.
Check, with a few REST calls only:
1. Open issues (`gh api 'repos/igalgerman/oren_study/issues?state=open&per_page=100'`): labels that contradict each other or
   the `Blocked by: #n` lines; in-progress with no runner comment for hours; an owner-lane issue an agent could do.
2. Open PRs (`.../pulls?state=open`) and their comments: red checks nobody fixes, `VERDICT: PASS` but not merging, PRs not moving.
3. The runner's own comments (`Runner: ...`, `RESULT:`, `QUESTION:`): stuck runs, a QUESTION nobody relays, DONE with no PR.
Then post ONE comment on the open issue labelled `ai-observer` (create it once if missing: title `AI observer (cloud)`,
label `ai-observer`): at most 5 lines, each exactly
`OBSERVER: <what is wrong, with #n> -> <the fix, who does it (orchestrator / worker / owner)>`
or the single line `no problems`. "owner" only when it is truly his decision. Nothing else in that comment.

## Nightly retro
Play data never goes to GitHub (#786): post only conclusion lines, no play numbers, answers, minutes or kid words.
## Nightly retro
You are the NIGHTLY RETRO of the Oren study flow for today (Asia/Jerusalem date). Read-only except the one issue below.
Follow docs/agents/skills/retro.md for the DAY (today's issues, PRs, runner/reviewer comments, `Deploy failed`/canary issues,
the `ai-observer` issue comments), then docs/agents/skills/handoff.md for the two handoffs. Every proposal points to a concrete
moment (an issue/PR #n, a comment time HH:MM); no evidence -> leave it out. Play log: read today's with the section "Play log"
above (summary endpoint or tools/playlog.py with `LOG_READ_KEY` from the environment, never ask for the key) and end the issue
body with `PLAYLOG: HTTP <status>, <n> sessions` (status code and session count only, never the key or raw events). If the issue `Daily retro <date>` exists: stop.
Else create it (labels `retro`, `P2`) with exactly this body:
```
Nightly retro (cloud scheduled task, #289). Nothing was applied: the orchestrator turns the accepted ones into tickets.

SYMPTOM: <symptom of last night's retro> | NOW: gone|still there | COUNT: <last night> -> <now>
(#1826: first, one SYMPTOM line per RETRO line of the previous `Daily retro`, counts only (issues, PRs, alarms), never play data; gone = count 0; `python3 tools/runner/retro_answers.py` helpers build the line)
RETRO: <proposal, one line> | EVIDENCE: <#n / HH:MM>
(at most 7 RETRO lines, most valuable first)
HANDOFF-INSPECTOR:
<short handoff for the next inspector session: state, open threads, what to watch>
HANDOFF-ORCHESTRATOR:
<short handoff for the next orchestrator session: state, open threads, what to do first>
```

## Game retro
Scheduled task `Nightly game retro` (#2108): Opus, effort medium, daily 23:30 Asia/Jerusalem (after the Factory retro), a fresh session. The PC side is `tools/runner/game_retro.py`
(idle alarm, neutral-text check, answer lines). Play data never goes to GitHub (#786). If this file is not on main: stop at once.
You are the GAME RETRO of the study game: how the game plays and where it fails. Read-only except the one issue below.
1. Run the "Play log" check above; read the last 24 h of private play summaries and game checks (`python3 tools/playlog.py day <date>`, `/api/log/health?fmt=json`), using the play-review skill. Detail goes ONLY to the private reports folder, never to GitHub.
2. If the issue `Game retro <date>` exists: stop. Else open it with `python3 tools/file.py issue --project game --title 'Game retro <date>' --label P2` and exactly this body, at most 7 lines:
```
Game retro (cloud scheduled task, #2108). Nothing was applied.
GAME-RETRO: <recommendation as a task, neutral> | EVIDENCE: <#n or check id>
```
3. Neutral text only: never the kid's name, never play data copies (no percentages, minutes, answers or quoted words); counts and issue numbers only.
4. Answer lines (the loop of #1826): the orchestrator appends ` | ANSWER: #<filed issue>` or ` | ANSWER: declined: <reason>` to each line; before step 2 read the previous `Game retro` issue and put one line `LAST: <n> answered, <m> open` (counts only) at its top.
No game retro 24 h after the last one = a watchdog alarm `GAME-RETRO-IDLE` (never the owner); a recommendation with no answer line when the next run is due = `GAME-RETRO-ANSWERS`.

## Game health weekly
Scheduled task `Oren game health (weekly)` (#1069 G12): Opus, effort high, Sunday 20:30 Asia/Jerusalem, a fresh session. The PC side is `tools/runner/game_health_weekly.py`
(relay and the silent note). The design is `docs/design/1069-game-health.md` section 9. Play data never goes to GitHub (#786).
If this file is not on main: stop at once.
You are the WEEKLY GAME-HEALTH VERIFIER of the study game. Read-only except the one comment below (and, only if it is missing, the rolling issue of step 5 and the filer hand-off of step 6). Never edit, merge, label, close or open anything else.
1. Run the "Play log" check above (`python3 tools/runner/logkey_check.py`); the read key is added by the proxy, never ask for it. No key: stop and say so in your output.
2. Read the weekly page json: `GET https://oren-game.pages.dev/api/log/health?fmt=json` (no key header). Take every red or yellow check and every flagged session in it.
3. For each flag read its raw events (`GET https://oren-game.pages.dev/api/log/raw?sid=<sid>`) and answer ONE question per flag: is this a real problem in the game,
   or an artefact (a test device, a parent playing, a sleeping tab)? Answer `confirmed` or `dismissed`.
4. Your report is your own session output (never GitHub): English, and ONE paragraph of Hebrew for the owner with no numbers (the #1172 / #784 shape: findings,
   recommendation, proposals NOT filed).
5. Post exactly ONE GitHub line: a comment on the rolling issue `Game health (weekly)` (missing: create it once with
   `python3 tools/file.py issue --project game --title 'Game health (weekly)' --body 'Rolling issue of the weekly game-health verification (#1069).' --label P3`, #956),
   the single line
   `RESULT: GAME HEALTH <ISO week, e.g. 2026-W49> confirmed: <ids>; dismissed: <ids>`
   Ids only: a check id (`E1`) or `check/area` (`E1/sHome`), separated by `, `; the word `none` for an empty list. Never a number, a percentage, a time, a session id,
   a family id, a word the kid said or a sentence: the PC drops and flags any line that is not ids only.
6. A confirmed flag whose neutral issue does not exist yet is handed to the filer by the same ids (`tools/game_health_file.py`), never by free text. Nothing else.
The PC relays the line to the orchestrator once; no RESULT line 26 h after the slot = ONE note to the orchestrator (never the owner, #899).

## Report registry (#2435)
`tools/runner/reports.toml` lists every scheduled report: period, producer proof (issue title or file + age), the consumer (owner of the action) and the consumer proof (issue closed, answer lines, or a read marker). The watchdog step `report_registry_tick` checks both; a miss = ONE alarm per report and period through `alerts.raise_alarm` (orchestrator / inspector; a watchdog finding never becomes an owner question), never Telegram. `pending = "#n"` lists a report whose job is not built yet (`game_health_weekly`, #1851: PC-side runner job per the owner decision of 5 Dec); the PC-side jobs write `last_drop` into their `.runs/*.json`. After acting on a marker report the consumer runs `python3 tools/runner/report_registry.py read <name>`. A new scheduled report gets its block in the same PR. Generalizes `GAME-RETRO-IDLE` / `GAME-RETRO-ANSWERS`.

## Where things go (#956)
File issues, PRs and questions with `python3 tools/file.py issue|pr|question` (the registry `projects.toml` decides the repo). Never raw `gh issue create -R`.

## Usage review (#1483)
Started by the watchdog (`tools/runner/usage_review.py`, no scheduled task to create): ONE Opus-medium cloud agent, first run 2026-12-03 09:00, then every 7 days (config `usage_review*`). The agent files at most one owner question with `tools/file.py question` (Hebrew), opens the issue `Usage review <date>` with `tools/file.py issue` (label P2; SUMMARY lines, one COST line, at most one `QUESTION: #n`) and posts a plain-Hebrew owner report comment (#784). The watchdog relays the summary once and sends the report to the inspector. No issue 6 h after a launch = a watchdog alarm (#844) and ONE retry launch; after that only an alarm until the next run. Files nothing else without the owner's yes.
