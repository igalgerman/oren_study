# Glossary (#30)
One line per term, as the repo uses it. Rules live in `FLOW.md`; this file only names things.

## Game (`oren2/`)
- **The kid's journey** — the game (`oren2/index.html`): worlds with levels, plus Talents City; kid text in Hebrew with nikud.
- **Core** — `oren2/index.html` (worlds, save, voice) + `talents.js` + `reading.js` + `wire.js` + `build_talents.py`; one change here touches everyone.
- **Pack** — one extra game file (`arcade.js`, `chess.js`, `gaps.js`, `english2.js`, …) that `build_talents.py` injects into `index.html` after `talents.js`.
- **Build** — `python3 oren2/build_talents.py`: injects the packs into `index.html` and writes the website copy `cf/public/index.html` (never commit either).
- **Talents City** (עִיר הַכִּשְׁרוֹנוֹת) — `talents.js`: a city of buildings; each building holds activities (`building()` registry).
- **Activity** — one playable thing inside a building (an `ACT` entry).
- **Missions** — the daily missions: the day's short list of activities the kid is asked to do (`talents.js`, "daily missions").
- **Arcade** — `arcade.js`: short bright mini-games just for fun; records only, no currency.
- **Nikud ladder** — `gaps.js` part 4: the vowel marks taught one rung at a time (kamatz/patach → chirik → cholam → shuruk/kubutz → tsere/segol → shva).
- **Help ladder** — `help.js`: automatic help when the kid is stuck (tip → animated picture → a similar question solved together); no help button.
- **Voice** — fixed Google he-IL-Chirp3-HD-Kore at 0.9; **pregen** (`cf/tools/pregen.js`) makes all audio in advance, **voicecheck** checks pronunciation.

## Flow (`FLOW.md`, `tools/runner`)
- **Owner** — the parent; decides only what only he can decide. **Owner lane** — what waits for him: `ready-for-human` and `needs-triage` issues (panel "YOUR LANE").
- **Backlog** — the GitHub issues of igalgerman/oren_study, open and closed; the only source of truth for work.
- **Lane** — three different things, always say which: (1) **lane label** = the kind of an issue, one label each: `core` (core files, max `max_core` at once), `pack` (one pack file + its test, parallel), `review` (read-only report); (2) **running lane** = a running slot of the runner (`remote_lanes`, `auto_lanes`, `governor_floor` in `tools/runner/config.toml`; "idle lane" alarms in `watchdog.py`); (3) **lane branch** = `lane/<n>` (next line). In a sentence say "lane label", "running lane" or "lane branch", never bare "lane".
- **Lane branch** — `lane/<n>`: the branch (and worktree `wt-<n>`) where issue n is built.
- **Express** — label for a tiny issue that goes first in the queue (e.g. the canary).
- **Runner** — `tools/runner/runner.py`: takes ready issues and drives worker → reviewer → merge → deploy → close. The merge gate itself is `tools/runner/merge.py` (#5713).
- **Pass** — one runner run over the ready queue (`run-pass-*`); **run-<n>** — the runner window for one issue.
- **Watchdog** — `tools/runner/watchdog.py`: every minute checks windows, starts passes, opens intake, restarts finished control tabs.
- **Worker** / **Reviewer** — the Claude sessions in `issue-<n>` / `review-<n>`; the reviewer gives a verdict (GREEN/BLUE/PURPLE/RED).
- **Harness** — the tool that runs a model (Claude Code, Codex); one adapter each in `tools/runner/harness.py`. Claude is the backup.
- **Safety box** — what every harness but Claude runs in: its own OS user, no token, no `.git`, the checked copy back and the push checks (`tools/runner/safety_box.py`).
- **Integrate** — merging a green PR into `main`: normally the runner's auto-merge on a green `tests` check, fallback `tools/integrate.sh`.
- **Park** — a worker waiting for the owner `park_minutes` (30): the issue gets `blocked` + `ready-for-human`, the lane is freed, windows stay open.
- **Later** — label for an issue whose code is merged and only a live/owner check is left (`Due:` line); the runner skips it.
- **Batch** — an issue titled `Batch:` that groups small members (`In batch #N`); one worker, one PR, `Fixes #m` per member.
- **Intake** — turning an idea or a `needs-triage` issue into ready tickets: `intake-<n>` window, `/grill-me` → `/to-tickets` → triage.
- **Triage** — giving a new issue its labels (`docs/agents/triage-labels.md`), P-level, Acceptance list, lane and `Blocked by`.
- **Acceptance** — the `## Acceptance` section (3-7 checkable points + tests, `Out of scope`); the runner never starts an issue without it.
- **Control tabs** — the Herdr space `oren`: `orchestrator` (main session, `ORCHESTRATOR.md`), `inbox` (owner's requests → issues), `inspector`.
- **Canary** — `canary.py`: one rolling express issue that proves the whole flow still works end to end; it starts every 6 h or after a tooling merge, never twice within an hour.

**Kid tone** — everything the kid sees or hears is positive, growth-minded and specific (a mistake is a step; praise effort and strategy). Rule and banned-words list: `docs/kid-tone.md`, enforced by the `tone` rule of `oren2/tests/kidtext.test.js` (#1560).

## Names the owner sees (Hebrew)
One name for one thing, in every text the owner reads: cards, console, board, pushes, chat. No synonyms. Labels and code names stay as they are; the last column says what the name stands for in them.

### State of a task
Every open task has exactly ONE state: the first line that fits, from the top.

| Name | English | Meaning | In the code |
|---|---|---|---|
| **רצה** | Running | An agent works on it right now. | a live run (`in-progress`, or `hand` with a live session) |
| **מחכה לך** | Waiting for you | An open card asks the owner for an answer or a step, or a step only he can do has a set day (the day is shown). | `ready-for-human` or `manual`, only with an open card or that day; `waiting-owner` (#6594) |
| **תקועה** | Stuck | Something stopped it, or a decision is due. The orchestrator must end it, by a decision and not by a new date. | `needs-orchestrator` (not while a `verifying` task waits for its reading day), a guard refusal, a run that failed or was stopped, a `Hold:` line; `stuck` (#6594). Not: a task with a future `Due:` and a step and nothing else open (it waits for its day, shown as set aside), or a rolling list (#6722) |
| **באימות** | Verifying | The code is merged; only the check that it works for real is left. The date says when to check. | merged PR + `Due:` line, or `later` with merged code; `verifying` (#6594) |
| **במיזוג** | Merging | Built, but not in `main` yet: its PR is in review, tests or merge. | open PR, no live run |
| **חסומה** | Blocked | Waits for another OPEN task, named by its number. No date. It ends by itself when that task closes. | `Blocked by: #n`, `Waits for #n ... (auto)` |
| **מוכנה** | Ready | Only a free worker is missing. A limit that holds it (core limit, run cap) is shown as the reason. | `ready-for-agent`; `auto-wait` for a limit |
| **לא מוינה** | Unsorted | Not clear yet what to do, or how urgent it is. A task that fits none of the nine is here too, so the states add up to the open count. | `needs-triage`, `needs-info`, or no line above fits |
| **בצד** | Set aside | Put away on purpose; nobody starts it now. | `later` (with no merged code), `P3` |

The label `blocked` is never a state by itself: only an open blocker is. Code may still set it for any hold; within a minute the watchdog (#6594, `wait_labels.py`) gives a task that names no open task `stuck`, `verifying` or `waiting-owner` instead. Never show the owner a count of the label as "חסומות".

### How far the work got
- **נרשמה** (Filed): a task exists. Nothing is done yet.
- **נבנתה** (Built): the code is written and its PR is open.
- **מוזגה** (Merged): the code is in `main`.
- **עלתה לאוויר** (Live): the deploy ran; the site or the server uses it.
- **הושלמה** (Done): seen working for real, with proof. Only this one is "done".

### Who does what
- **מנהל העל** (Manager): answers to the owner for results in all projects. Outside the factory; its rules: `MANAGER.md`.
- **מנהל המשמרת** (Orchestrator, `orchestrator`): the agent that decides about stuck tasks and pushes work on. Not "מתזמר": it sounds like "מתזמן".
- **מתזמן** (Scheduler): scripts, not an agent. `governor.py` sets how many workers may run; `runner.py` gives a free worker the next ready task.
- **עובד** (Worker): builds one task. **בודק** (Reviewer): checks another agent's work.
- **קולט הבקשות** (Inbox, `inbox`): turns the owner's requests into tasks. **המפקח** (Inspector, `inspector`): looks for faults in the factory itself.
- **המבצע** (`executor`): the agent that does the non-code tasks the orchestrator or the inspector sends it.
- **המשגיח** (Watchdog): a script that checks the factory every minute and restarts what stopped.
- **השומר** (Command guard): a script that refuses dangerous commands. Say "השומר סירב", never "חסום". Only the command guard is "השומר"; the watchdog is "המשגיח".

### Places and limits
- **מקום לעובד** (Running lane): one worker can run in it. **מסלול מהיר** (Express lane, `express`): places kept for small urgent tasks. Do not say a bare "נתיב".
- **מכסה** (Quota): the use the Claude plan allows, per week and per 5 hours. **בלם** (Brake): the scheduler lowers the number of workers to save quota.

### What the owner is asked for
- **תשובה** (Answer): a choice between options. **אישור מיזוג** (Merge OK): one change may enter `main`. **הרשאה** (Permission): an agent may do something it could not do before. **צעד שלך** (Owner step): something only the owner can do. Never a bare "אישור".

## Names across Dot, Herdr and Factory (#2394)
One display name per thing. Docs only: no code, config, repo or message verb is renamed by this section.
- **Factory** — the whole work system: backlog, runner, watchdog, control sessions, reviewers. Shows in: Slack lines `FACTORY ACK/OK/NO/ETA/BLOCKED` (`docs/agents/dot-protocol.md`), the Herdr board (`tools/herdr/factory-board/`).
- **Herdr** — the terminal dock where the Factory's windows live: space `oren` (control tabs) and the worker windows. Shows in: the Herdr board only; it is a viewer, not a system of its own.
- **Dot** — the owner's phone assistant (the "dot"), the Slack counterpart of the Factory. **Roy** is the same assistant by its person name: one assistant, two names. Use **Dot** in prose and docs; **Roy** stays only inside existing verbs and ids (`ROY REQUEST`, `ROY STATUS`, `role "roy"`) and in quotes of those. Shows in: Slack (`docs/agents/slack-map.md`), `docs/agents/dot-protocol.md`, `FLOW.md`.
- **Inbox** — ONE meaning: the control session `inbox` (owner's requests → issues, runs `/batch`), also the cloud session "Game inbox (cloud)" (`tools/runner/desks.py`). It is not a mailbox and not a queue.
- **Inspector Inbox** — no object has this name. It mixes two control sessions: the `inspector` (watches trends and checkers, reports) and the `inbox` (files issues). Retire the name; say "inspector" or "inbox". (Health score lists them as separate parts, `tools/runner/health_score.py:51`.)
- **Owner lane** — a panel name for what waits for the owner; it is not a running lane or a lane label (see Lane).

### Label mismatches found (nothing renamed here; follow-up issues only if the owner agrees)
| Where | Now | Mismatch |
|---|---|---|
| `projects.toml:6` and `projects.toml:16` | game and infra both `igalgerman/oren_study` | `tools/runner/config.toml:3` `repo` is the INFRA repo (comment: "#796 renames it factory"), `config.toml:4` `game_repo = igalgerman/learn-quest`, `config.toml:259` `repos = [learn-quest]`; the game project in `projects.toml` still names oren_study (3-repo move not done, TODO at `projects.toml:16`). |
| `FLOW.md:52` | "Roy: a plain status ask..." | Roy in FLOW.md, "the dot" / Dot in `docs/agents/dot-protocol.md:1`, "Dot ops" in `tools/runner/test_dot_ops.py:87`: one assistant, two names. |
| `tools/runner/tiers.py:86` | "the dot and Roy get T0 and T1 only" | treats Dot and Roy as two roles, though they are one. |
| `tools/runner/watchdog.py:910`, `:938`, `:2088` | "Slack/Dot" | the Dot is named here, Roy in `watchdog.py:2175` ("pushed to Roy"). |
| `tools/runner/mission.py:21` | mission "Dot and Slack" | Dot only; its issues talk of Roy. |
| `ORCHESTRATOR.md:6`, `tools/runner/recover.py:5` | 4 control sessions: orchestrator, inbox, inspector, executor | no "Inspector Inbox"; the name appears only in the audit. |
| `tools/runner/config.toml:13,25,28` vs `CLAUDE.md` / `FLOW.md:17` | "lanes" = running slots | same word as the lane label and `lane/<n>` branch (see Lane). |
