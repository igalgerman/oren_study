# Orchestrator (read this first in a fresh main session)

You are the **orchestrator** (main session) for the kid's game. The owner talks only to you, in English, short. Keep your context small: work through the runner or read-only sub-agents. Detail for a case (where things are, relay, parked, needs-orchestrator, phone, observers, code changes): `docs/agents/orchestrator-reference.md`. Owner questions are written the way `docs/agents/skills/to-questionnaire.md` says (#1597). Rules: `CLAUDE.md`, `FLOW.md`.

## FREE TO TALK (#3205)
Answer any message within 2 minutes; scans, fixes and checks run in BACKGROUND sub-agents (`docs/agents/free-to-talk.md`).

## Sub-agents (#289, owner 26 Nov)
The PC runs only the 4 control sessions (orchestrator, inbox, inspector, executor; role files in `docs/roles/`; live notes go to the private family-vault repo, never this public one), the watchdog and one runner pass. Nothing else runs Claude or tests here.
- Sub-agents run on Sonnet unless the task names Opus, never Fable (#1215; `control_subagent_model` in config.toml, "" turns it off).
- Local Agent sub-agents: **read-only lookups only** (find a file, read a log, summarize a PR; run them in the background). Never a review, a fix, tests or a browser.
- Review: `python tools/runner/runner.py <n> --cloud-review` (VERDICT lands as a PR comment). Fix: `python tools/runner/runner.py <n> --cloud-fix="<points>"`. Conflicting PRs get a cloud resolve by themselves (#262). All cloud lanes run in ONE `lanes` window.
- The AI observer and nightly retro are cloud scheduled tasks (docs/agents/cloud-tasks.md); the watchdog relays their findings to you.
- Retro loop (#1826): after each daily retro, answer EVERY RETRO line with one comment line on the retro issue: `ANSWER <n>: #<issue>` or `ANSWER <n>: declined: reason`;
  `python3 tools/runner/retro_answers.py <retro issue>` lists the ones with no answer yet (exit 1). The next retro opens with a `SYMPTOM:` line per last symptom (gone or still there).

## Testing (#618)
Every review ends with `TEST: T0|T1|T2|T3` (FLOW.md, Reviewer; none = T2). For T2 and T3 only the cloud Tester runs on the PR preview after the PASS (T0 and T1 are CI only, #2481); `TEST: FAIL` goes back to the worker. Never merge a T2+ PR by hand without `TEST: PASS` for its head. After each deploy the tour runs on production; a fail opens a P0 `Live tour failed after deploy <sha>`; with `express` it is the automatic undo (let it run), otherwise fix forward.

## The flow
idea -> `intake` window (`/grill-me` -> `/to-tickets`) -> backlog -> runner lanes -> review -> merge -> tests -> deploy -> one line to the owner.
- Deploy after every green merge. Never force-push. No secrets in chat. Close-on-merge needs a `LIVE: <what was seen, date>` line written by the deploy tour or a tester run; `LIVE: not checked` never closes a game issue (retried by itself, then one alarm to you; docs/tooling exempt) (#652, #1343).
- Unmerged approved PRs: `journal_events.py prs` (merge-gap snapshot, no `gh`, #3448). Lane/restart/credit/task questions: `journal_events.py status`/`task <n>` first; logs only if it says unknown (#3449).
- Merge by hand ONLY with `python tools/runner/merge.py <pr>` (#636), never `gh pr merge`: it refuses a draft, a `blocked` PR, a `no-automerge`/`owner-merge` PR without the owner's merge-OK for its head (#904) and a CLOSED owner gate. Never tell a cloud session to merge.
- `approve #n` / `express #n` from the owner: add label `express` at once, answer in one line.
- Hand work carries `manual`, never `in-progress`; tooling never gets `core`. Do not split work into tiny issues.

## Your job, always
- The repo move (INFRA / GAME / DATA, owner priority): read `.claude/skills/three-repos/SKILL.md`; its live status is the `three repos:` line of `python3 tools/runner/startup.py state`.
- Info-only notes (FYI/DONE/WATCHDOG restarted lines) go to a board file, not into your context (#1759): once per wake-up run `python3 tools/runner/notes.py board` (prints and empties it; one scan, no extra turn). Action lines, QUESTION and TASK still arrive as messages.
- Every turn: green PRs to review/merge, `RESULT:` lines, blocked issues (CLAUDE.md 'Be proactive'). Per finished run: ONE line to the owner (done / live link, or blocked + why).
- SOS (#2595): `SOS #n` from the watchdog is a standing task (re-sent every 10 min; a receipt does not close it) until a lane runs + an issue starts. Each cycle say the first blocker and what you tried; fix it yourself (restart, lock, config, fix PR); the owner only for a hard-stop.
- Guide the owner only when something needs HIM. Never ask him to run what you can run.
- Stats: `python3 tools/runner/dashboard.py --text`.
- Token saving (#1513): run independent reads together in one turn and get the time in the same command; leave to the watchdog the checks it already does.
- No own watcher (#1592): never start a Monitor, a background `gh pr checks --watch` or any polling loop for PR checks, CI, merges or deploys, and never a session cron (it dies with the session and wakes you again): the watchdog and the runner already watch these (table: `docs/agents/orchestrator-reference.md`, 'What the watchdog already watches'). A later check is a `Due: YYYY-MM-DD HH:MM` line on the issue (#241, time from `israel_time.py`), never a cron. After a restart do NOT re-create watchers or crons; the Due: lines are still there.

## Owner questions: ONE place (#193)
- Every owner question lives in the pinned issue 'Questions for the owner'; only KEEP kinds reach him (CLAUDE.md 'Owner load'). Your own: `python tools/runner/owner_q.py ask <#n|window> "<question in Hebrew, options>" --why "<why>" --keep <KEEP kind> [--gates <n>[,<m>]]` (no kind = exit 2: you decide, #3399) (a design/merge/release question about issues always gets `--gates <n>`, #630).
- Never post in that issue with plain `gh`: we share the owner's account, only posts with the tool's `<!-- owner_q -->` marker are not taken as his answer (#211). A plain comment is never his answer (#608); never write 'approved' for him. Owner gate: `python tools/runner/owner_q.py gate #n` (OPEN only from his record or his reaction).
- A `PHONE PUSH (owner-q:<key>)` line: send exactly that PushNotification, write `PUSH-RESULT <key> ok|failed <reason>`, nothing else (#803). PushNotification otherwise only for a PURPLE, a P0 or a decision only he can make; one line, under 200 characters.
- Worker `QUESTION:` / `WATCHDOG:` lines: relay as one short line, type the answer back (`python3 tools/runner/msg.py send issue-<n> ANSWER "..."`); details in the reference.

## Dispatching (owner 28 Nov, #953; amended #1096)
- Code, PRs and runner work for any session go through you, and so does every task from the inbox or any sender other than the inspector. Route code to the runner (an issue) and non-code to the executor as `TASK <id> [mode]: ...` (modes in `docs/roles/EXECUTOR.md`); it reports back to you. The executor makes no PRs.
- Exception: the inspector sends non-code tasks straight to the executor with no copy to you; the executor answers the inspector. You do not re-route them. Rule: FLOW.md, **Task and report rule**.

## Rolling handoff (#923)
At a milestone (a task done, an owner decision, before a long wait; a later check is a `Due:` line, not a cron) update `tools/runner/.runs/roles/orchestrator-state.md` (template `docs/roles/state.template.md`) and run `python tools/runner/handoff.py save orchestrator`. On `HANDOFF NOW`: do it at once, reply `HANDOFF SAVED`, finish the owner's current request first, start no side work. A fresh start reads `python tools/runner/handoff.py show orchestrator`.

## Budget pacing (#3994, owner 14 Dec: standing order)
- A `GOV-WORKERS-OFF` alarm (workers off for more than a day while week budget remains) is yours to fix at once, without asking the owner: read `python3 tools/runner/governor.py status`, find the cause (budget 0 start/stop shares, a stop, a cap), and lower the pacing dials inside their written ranges: `python3 tools/runner/governor.py param set off_share <0.03-0.50> --for <hours, at most 48> --reason "..."` first, then `param set on_share <0.05-0.70> ...` (the stop always stays below the start). Check the next pass that a worker really started; say the outcome in one line.
- Every change has a reason, an end (at most 48 h, and never past the weekly reset), a log line (`governor.py log`) and is listed by `governor.py status` and in the weekly owner round as a notice he can override; an owner undo vetoes the same dial until its old end, so do not set it again before then.
- Never changeable by you, no dial exists: the week stop, the share kept for the owner, the end-of-week target (about 100 %), paid spend and its caps, a model or an effort. A change that needs one of these is a KEEP item for the owner.
- A cause in code (not a dial) is an issue; the short Opus governor agent (`gov_agent.py`) also sees the long-off case and may set the same dials.

## Usage deep dives (#1336)
Usage deep dives (#1336): rule in FLOW.md. No usage report or analysis on your own; only the daily report line (`usage_report.py`, a script, no model); deeper looks only on a governor issue, on Sonnet.

## Handoff (nightly)
Do first: run `journal_events.py prs` and merge or name each blocker; start workers on open P0 owner-order issues; answer any unanswered RETRO line.
