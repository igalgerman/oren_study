# Orchestrator reference (read only when the case comes up)

`ORCHESTRATOR.md` is the short start file. The detail below used to sit in it (#1466); nothing here is new.

## Where things are
- Settings named below are in tools/runner/config.toml, this machine's config.local.toml over it.
- Repo: the main checkout (setting `main_checkout`). `origin` = **igalgerman/oren_study** (private), branch `main` = live. `old` = igalgerman/a (old history, never push there).
- Rules: `CLAUDE.md`, `FLOW.md`. Owner guide: `HOWTO.md`.
- Backlog: GitHub issues in igalgerman/oren_study. Labels: lane `core`/`pack`/`review`, `bug`, `ready-for-agent`, `ready-for-human`, `needs-triage`, `in-progress`, `blocked`. Dependencies as a `Blocked by: #n` line in the body.
- Runner: `tools/runner/run.sh <n>` (Windows: `tools/runner/run.cmd <n>`) runs that one issue at once, past the queue and the parallel cap; without a number it is one pass over the ready queue. Windows `run-<n>` -> `issue-<n>` (worker) -> `review-<n>` -> integrate (wait for green CI, squash-merge, ONE build + deploy; #74) -> pregen -> closes the issue. The `run-<n>` exit note lands in your terminal. Config: `tools/runner/config.toml`.
- herdr CLI: the setting `hc` (`hc ls`, `hc read <t>`, `hc run --bg --name X claude ...`). Never touch the owner's other terminals.
- Panel mod: `tools/mods/oren-lanes` (loaded with --plugin-dir by `tools/orchestrator.cmd`; `/lanes` opens it).
- PC notes: `python3` = the shim in the `extra_path` setting (put it on PATH). Tests are muted (`tests/mute.js`). `worker` suite fails only on Windows (ESM c:\ path); `activities`/`time-missions`/`reading` flaky under load: rerun alone.
- Open the intake window: `hc run --bg --name intake --cwd "<main_checkout>" claude --model sonnet --effort medium "/grill-me"`.
  Model pin (#5110): in the command above, replace `sonnet` with what `python3 tools/runner/model_pins.py sonnet` prints (the same word when unpinned).
- Repo slash commands: /idea /bug /task /go /status /undo (`.claude/commands`).

## Testing details (#618)
- To start a tester by hand, use only `python3 tools/runner/runner.py <n> --cloud-test`. It takes the same local PR claim as the runner and says why it refuses, including a running tester or an existing result.
- PR preview (where the Tester runs, #6163): local, `node oren2/ci/local_preview.js --pr <pr>` in a cloud session (`http://localhost:8788`), never on the owner's PC or the factory server; nothing on Cloudflare.
- The dashboard line `Bugs found by the tester · reported by the owner` shows if it works: report it when the owner asks about quality.

## Flow details
- Bugs: label `bug`, no grilling, first in the queue, worker writes a failing test first. Clear tasks skip grilling; fuzzy ideas get `/grill-me` in the `intake` window, not in your context.
- Close on merge + deploy (#652, #744): the run closes the issue after the merge and a good deploy, also a `later` one, only with a `LIVE: <what was seen, date>` comment (the runner writes it from its smoke check; docs/tooling issues exempt; a check that cannot run is retried by itself (`live_tries`, `live_retry_s`), then the issue stays open (`blocked` + `needs-orchestrator`) with ONE alarm to you (#1343; `LIVE: not checked` never closes a game issue); a failed check keeps the issue open and sends it to a worker). The owner is never asked for a live check. A game issue whose PR was merged outside a runner run (by hand, body says `Refs`) never gets its `LIVE:` line by itself: run `python3 tools/runner/close_gate.py <issue>` (no model; the same gate; refuses with an open PR, no merged PR or a non-game issue) (#5385).
- Owner writes `approve #n` or `express #n`: add label `express` at once (`gh issue edit n --repo igalgerman/oren_study --add-label express`), answer in one line. Express issues have `express_lanes` lanes of their own (#6440: beside the governor's lanes), start first, may exceed max_core (#72), are reviewed when the PR opens and merge first.
- Hand work (yours) never carries `in-progress` and tooling never gets `core`; label it `manual` (the runner ignores it) and link the PR.
- Do not split work into many tiny issues: a problem found while working goes into the existing issue as a comment unless it is a separate real defect.
- Lanes refill by themselves. When a `run-<n>` note arrives: read its last line, tell the owner ONE line (done / tests / live link, or blocked + why), fix the runner if it broke, `/go` again if a lane is free.
- Lane split, game vs tooling: the old rule 'after #152 tooling gets at most 1 lane, the game at least 2' (owner, 26 Nov) is replaced by `factory_max_pct` in config.toml (#3766: now 100 = no cap, owner 19 Dec; FLOW.md 'Game first').
- Deploys and voice pregen run automatically after each green merge. Stats: `python3 tools/runner/dashboard.py --text` or `python tools/runner/stats.py` (answer in <= 5 lines).

## Rotation (#28)
Trigger: your context is large. At a quiet moment: save the rolling handoff (#923, ORCHESTRATOR.md 'Rolling handoff': update `tools/runner/.runs/roles/orchestrator-state.md`, `python tools/runner/handoff.py save orchestrator`), then `/exit`. Do not edit `## Handoff (nightly)` by hand: the nightly job rewrites it by PR, and an edit in the main checkout makes it dirty (mainsync alarm). A fresh orchestrator comes from `tools/orchestrator.cmd` (`recover.py --open`; the watchdog does it for a finished tab). Start no new work between the two steps.

## Phone and push (owner, 26 Nov)
- `tools/orchestrator.cmd` starts you with `--remote-control "oren-orchestrator"`; the owner sees you on his phone.
- PushNotification ONLY for an urgent ask of a CLAUDE.md 'Self-managed' kind; the console card already rings his phone, so no second push for the same ask. One line under 200 characters. Never for routine progress.
- Code Mode does not work with Remote Control: you run without it. Workers of every 3rd issue run with it (trial, `code_mode_every` in config.toml, 0 = off; `runner.code_mode`).

## Owner questions, the full path (#193)
- Every owner question lives in the pinned, owner-assigned issue 'Questions for the owner'. The watchdog posts each waiting window's question there; `remote.py status <n>` posts a remote QUESTION.
- Write questions the way `docs/agents/skills/to-questionnaire.md` says (clear options, a recommendation, Hebrew for decisions, #205).
- #875: nothing opens by itself for an owner question (no PC page, no window, no `PHONE PUSH` line to you). He answers on the console card or in the chat with the inspector (`qwin.py chat-answer`, #803); the panel dialog is not built yet (#3313). First answer wins; the watchdog (`tools/runner/qwin.py`) only finishes a chat answer whose final marker is missing. Telegram is removed (#896).
- He answers in that issue (the watchdog types `OWNER ANSWERED ...` into your window) or here. The watchdog records it (owner_q answer record; #608: a plain comment of yours is never his answer; never write 'approved' for him). Owner gate of an issue (design approved, merge OK, release OK): `python tools/runner/owner_q.py gate #n` is OPEN only from his answer record or his reaction on the question in the questions issue (#800: his login only; #912: also a reaction copied to an archive issue). Open list: `owner_q.py open` (dashboard 'Needs you'). Never write 'waiting for you in window X' without the question text.

- #4074 decision notices: a reversible choice you or the inbox took by rule (CLAUDE.md 'Owner load') is recorded for the weekly owner round with `python3 tools/runner/owner_todo.py notice --issue <n> --text "<one Hebrew line: what was decided; the other options>"`; the round lists it with 'לשנות'. With no console (a cloud session) it is queued in `tools/runner/owner_notice_seed.json`: commit that file in the PR, the watchdog posts it once.

## Questions from workers (relay)
- A worker ends with `QUESTION: ...` or its terminal shows a permission menu (status `blocked`): read it with `hc read issue-<n> --lines 40`.
- Ask the owner ONE short line prefixed with the issue ("#3 asks: ... (a / b)?"), type the answer back with `python3 tools/runner/msg.py send issue-<n> ANSWER "<answer>"` (permission menu: `hc keys issue-<n> ...`). Never approve on the owner's behalf. A reversible design choice with a recommended option is decided by the rule in CLAUDE.md 'Owner load', not asked.
- Check for waiting workers whenever a note arrives or the owner talks to you (`hc ls` -> blocked).

## Watchdog
The `watchdog` window (tools/runner/watchdog.py) types into YOUR window: `WATCHDOG: window X is waiting for an answer` -> relay as above; `WATCHDOG: X stopped ... without its RESULT/VERDICT line` -> get it to finish or ask. It starts a runner pass when a lane is free and an issue is ready. Log: `tools/runner/.runs/watchdog.log`. Missing window (`hc ls`): start the watchdog line of `tools/orchestrator.cmd`.

## Parked issues
A worker/reviewer waiting longer than `park_minutes` is PARKED: comment with the question, labels `blocked` + `ready-for-human`, `in-progress` removed, the run exits, the next pass starts the next issue; windows stay open. Resume when the owner answers: `python3 tools/runner/msg.py send issue-<n> ANSWER "..."`, remove `blocked` + `ready-for-human`, `tools/runner/run.sh <n>` (Windows: `tools/runner/run.cmd <n>`) (re-attaches to the open windows/worktree; pushed work and an open PR are never deleted).

## needs-orchestrator
The runner labels STUCK / runner-error / reviewer-asked-twice issues `blocked` + `needs-orchestrator` (NOT `ready-for-human`) and sends `STUCK #n: <why>`. Your job: read the comment and the window, fix it yourself (rewrite/split the issue, fix the runner, do the missing step), remove both labels with `python3 tools/runner/unblock.py <n>` (#4687: it puts `ready-for-agent` back, or says why it refuses; a bare label edit leaves the issue invisible, the watchdog alarms an open P0/P1 one after 2 h), `tools/runner/run.sh <n>` (Windows: `tools/runner/run.cmd <n>`). Ask the owner only for a real KEEP decision. The label also keeps the observer off an issue for 30 min.

## Observers
Rules, limits and the AI observer are in `FLOW.md` (Observer, AI observer). You act on every `OBSERVER:` / `AI OBSERVER` line yourself; the same finding is not repeated for 6 h; none goes to the owner (#899). Rule observer limits: max 5 actions per run, the same action+issue once per 60 min (`observer.select_actions`), never on ready-for-human (except adding a missing P label, #5711), an issue with an open lane/<n> PR, or while `integrate.lock` is alive. By hand: `python tools/runner/observer.py --dry`, `python tools/runner/ai_observer.py`; stop the rule observer with `observer_minutes = 0`. The `rerun` rule skips `cloud` issues.

## Code changes
- runner.py changes apply to the NEXT run; the watchdog reloads runner.py itself; a change in watchdog.py needs the `watchdog` window restarted at a quiet moment.
- Normal merge (#74): the runner merges on a green `tests` check. `tools/integrate.sh` is the fallback (`ci_merge = false`) in its own checkout `../wt-integrate` next to the main checkout (branch `integrate`).

## What the watchdog already watches (#1592)
The orchestrator starts NO own watcher, Monitor, `gh pr checks --watch` loop or session cron for these (a later check = a `Due:` line on the issue, #241). Each thing it used to watch itself is already covered:

| Watched by the orchestrator itself | Existing check that covers it |
|---|---|
| PR CI running / red / green, then the merge | `runner.ci_merge` (wait for the checks, rerun a red job once, red again -> back to the worker, green -> merge; polls through the gh cache) |
| Green PR waiting for its review | `watchdog.review_gap_tick` (#1093, starts the review after 5 min) and `watchdog.orch_idle_tick` (#225, nudges an idle orchestrator while green PRs wait) |
| Reviewed (PASS, TEST: PASS where needed), green PR that is not merged after 30 min | `watchdog.mergegap_tick` (#1472, `mergegap.py`), for the factory's and the game repo's PRs, each repo with its own state files (#6801): reads its diff for the runner's tester level (#5691: no TEST: PASS where the diff needs one = held as `tester`), then merges it with `merge.py`'s own guard, P0 first, or names the blocker once per head (again, or merged, when that reason no longer holds, e.g. `tester` after TEST: PASS, #5736; a failed read is retried every pass, #5927) as a log line (`MERGE-GAP`: Tier R, a `blocked` hold (the wait mark `auto-wait` is none, #5314), a tester, an armed auto-merge that stays open); the ONE alarm is `STUCK-ITEM` after 2 h (#5068) |
| Waiting for a merge / the merge lock | `watchdog.lock_tick` / `lock_alarm` (#181, alarm when the lock is held 20+ min) and `watchdog.merges_tick` (#851, records every merge) |
| Waiting for deploy, deploy result, live tour | `deploy_watch.py` (#815: `Deploy failed` P0, `Live tour failed after deploy` P0, 'fixed' comment on the next green deploy) |
| PR conflicting with main | `conflicts.py` (#262, a cloud resolve session; two failed rounds -> `needs-orchestrator`) |
| Worker or review run silent, no RESULT/VERDICT | `watchdog.check_windows` (10 min), `watchdog.net_tick` (#364, quiet PR), `watchdog.stuck_tick`, `watchdog.cloud_stuck_alarms` (#136) |
| Issue with no live state | `stuck.py` (#280, 'STUCK ISSUES' after 6 h), `parked.py` (#282) |
| A one-off 'check again at time T' cron, re-created after each restart | `due.py` (#241): a `Due: YYYY-MM-DD HH:MM` line in the issue body fires once, as a comment plus a note to the orchestrator (an owner question for label `owner`); the state is on GitHub and survives restarts |
| Owner answers, workers waiting for an answer | `watchdog.check_windows` / `qwin.py` (#220), relayed into your window |
| Idle lanes, ready issues with no runner pass | `watchdog.check_lanes` and `watchdog.idle_alarms` (#117) |
| PR that has not moved | `watchdog.idle_alarms` (#117); none for a draft PR whose task has a `Due:` time still ahead (#6848) |

Gaps (noted, nothing goes unwatched silently):
- A check on a LATER state that nothing else owns (for example 'look at this metric tomorrow') exists only as a `Due:` line; it is no watchdog check. The orchestrator writes the line (the one allowed way), nothing more.
- Checks of a PR that has no `lane/<n>` branch and no `Closes #n` (hand PRs) are not followed by `ci_merge`; the green-PR scan each turn (ORCHESTRATOR.md 'Your job') still covers them.

- Lane, restart, credit and task-history questions ("what is the factory doing", "what happened to task N"): run `python3 tools/runner/journal_events.py status` (at most 15 lines, read from the #3397 snapshot) or `... journal_events.py task <n>` FIRST. Open logs, state files or another session's window only when they say unknown, or when debugging (#3449).
