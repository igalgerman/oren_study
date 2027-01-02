# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

Edit the "Label in our tracker" column to match whatever vocabulary you actually use.

## Lane labels (this repo)

Every ticket also gets exactly one lane label, so parallel sessions don't collide (see `FLOW.md`):

| Label | Meaning |
|---|---|
| `core` | Touches core files (`talents.js`, `core.html` (the core, #791), `reading.js`, `build_talents.py`, `wire.js`, `tests/run.sh`). At most the core limit of `core` tickets in progress at once (rule in `tools/runner/core_limit.py`, #903, between `max_core_min` and `max_core_max`; `max_core` in `tools/runner/config.toml` is only the owner override). |
| `pack` | Only inside one pack file + its own test. Many can run in parallel. |
| `review` | Read-only check (content, clutter, screenshots). Produces a report, no code. |

## Area labels (project and sub-project tags, #3957)

Every issue gets exactly one project label `area:<key>` and, when that project has sub-projects, exactly one sub-project label `sub:<slug>` of that project.

- **Lists:** `[mission.areas]` (projects) and `[mission.subs.<key>]` (sub-projects, approved by the owner on 13 Dec) in `tools/runner/config.toml`; the meaning of each is its GitHub label description. Projects: `area:console`, `area:panel` (herdr panel, no sub-projects), `area:3-repos`, `area:factory` (runner, merge, lanes), `area:dot` (Dot and Slack), `area:credit` (usage and credit), `area:game`.
- **Who sets them:** the inbox at intake; `tools/file.py` (`--area`, `--sub`) and every automatic filer by themselves (paths and title; `mission.sub_for`: the earliest matching `words` in the title, else the table's `default`). Fix a wrong one by swapping the label.
- **New ones (owner rule, 13 Dec):** on every new task the inbox checks whether a new project or sub-project is needed. If so the orchestrator decides by the recommended option and reports it in one line (CLAUDE.md 'Self-managed'; the inbox prompt asks for his OK with the self-managed switch off and on, `owner-asks.md`). To create one: add it to the config AND create the GitHub label in the same change (`gh issue create` refuses a missing label).
- **Mechanical labels (#4834):** `tools/file.py issue` runs `tools/runner/triage_auto.py` (area/sub, and model:/effort: for the clear rows of `models.md`); the inbox checks judgment cases only (game files, no files, 4+ files: `triage_auto.py --last 20 --dry-run` lists them as "left for the inbox").
- **Panel:** one row per project at the end; it opens to its sub-project rows. Open issues with no project or sub-project show in their own row.
- **Hebrew title:** the inbox gives every issue it writes or triages one body line of its own, `שם בעברית: <short Hebrew title in plain words>`; the panel reads exactly that line. Never the kid's name. Automatic filers do not write it.

## Routing labels (runner)

| Label | Who acts | Set when |
|---|---|---|
| `blocked` + `needs-orchestrator` | the orchestrator (unblocks, splits, or asks the owner only if it is truly his decision) | worker `RESULT: STUCK`, runner error, reviewer asked for fixes twice |
| `blocked` + `ready-for-human` | the owner | a real owner question parked after `park_minutes`; or a task a human must do by hand (recorded as an `OWNER-ACTION:` line or the label `manual`; with no recorded question or step, or only answered questions, the watchdog returns it to the agents, #5721, #6060) |
| `blocked` + `auto-wait` | nobody: it ends by itself | #5830: a ready task whose file running work (or a waiting owner order) holds, or with an open `Blocked by` task, or the pick holds it (core limit, run cap, merge-OK, its own waiting PR). `auto_wait.py` (watchdog, each minute) swaps `ready-for-agent` for the pair, writes `Waits for #n ... (auto)` in the body, and swaps back when the wait ends. It never holds the merge of the task's PR (`mergegap.py`, #5314). A `blocked` task held for the owner or the orchestrator with no written reason gets the same kind of line; never add or remove `auto-wait` by hand |

**`blocked` means only: waits for another open task (#6594).** Scripts and agents may still set `blocked` for any hold (the two first rows above); each minute `wait_labels.py` (watchdog) swaps it, on a task that names no open task, for one of the labels below, which the picker skips like `blocked` and which are never counted as blocked. `ready-for-human`, `needs-orchestrator` and `hand` stay beside them. `ready-for-agent` or `in-progress` ends the state.

On a pull request, `blocked` is a deliberate hold (#6838): no merge, review or fix round until the label comes off; then it goes on by itself.

| Label | Meaning |
|---|---|
| `verifying` | merged code, only a live reading is left (`Due:` says when); it blocks no other task (#6445) |
| `stuck` | a guard refusal, failed runs or a due decision; one `Stuck: ... (auto)` line in the body says what ends it and who does it |
| `waiting-owner` | only the owner's answer or step ends it; one `Waiting for the owner: ... (auto)` line |

**Stuck tasks end within a day (#6722, `wait_labels.py`, same watchdog pass).** A held task with a future `Due:` and a step, and nothing else open, is not stuck: it reads `verifying` (merged code or a reading) or `later` until that day. `needs-orchestrator` goes by script once a decision is written after it was set (a `Due:`, a `Blocked by: #n`, `ready-for-agent`, or a close). A stuck task with no `Due: <time> (<who>: <step>)` line gets one at most 24 hours ahead, marked `set by script #6722` (a deadline, not a wait). When stuck days pass, the orchestrator gets ONE `STUCK DECIDE` list (no per-task reminder) and ends each: release (`unblock.py <n>`, remove `later` first), a named blocker, an owner card, or close with the reason. One new date is taken; a second is put back and refused. A guard or permission refusal only gets the date (and, for permission, one owner card); it is never released by the script. The daily owner summary counts tasks stuck over 24 hours (target 0).

**Every new stop has a cause and a next action within 15 minutes (#6812, `wait_labels.stop_pass`, same watchdog pass).** When `blocked`, `stuck`, `waiting-owner` or `needs-orchestrator` appears, the body gets one line: `Stop: <cause>. Next: <step>. Who: <who>. Until: <when> (auto)`. It goes when the stop ends.

| Cause | What happens |
|---|---|
| waits for task #n | released by script within 5 minutes after it closes (a bare `Waits for #n` line becomes `Blocked by: #n`) |
| technical failure (silent session, name taken, no verdict line, refused post, head moved) | the same step restarts by itself once, inside the caps of today; a second one in a row goes to the orchestrator at once as `STOPPED AGAIN`, with both logs |
| guard or permission | only the line: never restarted, released or listed |
| owner | only the line; his cards stay as they are |
| tests red, conflict, review points left, cap, the cause could not be read | with no action after 15 minutes: on ONE `STOPPED` list to the orchestrator |

The orchestrator's decision (a `Due: <time> (<who>: <step>)`, a `Blocked by: #n`, or a confirmed park) replaces the next step in the line. #796, the future plans, `keep-owner`, `hold-owner-design` and a `Hold:` for the owner get nothing at all; a task labelled for money, privacy or security never restarts by itself.

The owner's lane (panel "YOUR LANE") shows only `ready-for-human` and `needs-triage`. The observer (`tools/runner/observer.py`) checks this every `observer_minutes`.

## Route labels (#793)

One rule picks the repo a cloud session works in (`repos.route`): `project:<name>` (an added project with its own repo, `docs/add-project.md`) -> that repo, before every other label; else the first that is there decides: `game` -> GAME; `infra` -> INFRA; the `area:` tag (`area:game` -> GAME, any other area -> INFRA, also with `core`); `core` -> GAME; none -> INFRA. `tools/file.py` sets the `area:` tag at filing, so a new game task needs no other label. A worker in GAME gets its own prompt (`runner_projects.game_worker_prompt`, #796): it may order only files that are in the exported tree. A session that finds no files to change ends with `RESULT: STUCK wrong repo`; the runner flips the label once (`route-flipped`) and restarts; a second time goes to the orchestrator. Game starts use `game_checkout` (config.toml) as cwd. Every session for a PR (review, fix round, tester, approver, name redo, resolve) starts in the checkout of the PR's OWN repo (`runner.pr_checkout`, #6801), wherever its issue is routed; a missing checkout = no start and one line.

## Priority labels

`P0` urgent, `P1` high, `P2` normal (default when missing), `P3` low. A missing one is added at filing and by the observer (`task_hygiene.priority_for`: bug or main-red `P1`, polish `P3`, else `P2`; on `hand` / `manual` issues the observer adds only this label, #5711).
Inbox P-level rule (#1827): the inbox sets the P-level itself, so "P2 default when missing" above only covers an issue with no label; a feature issue is `P1` by default. `P0` only for a broken live game, a leak (privacy or secrets) or a safety issue for the kid; everything else is never `P0`. (The inbox prompt in `tools/runner/desks.py` says the same.)
## Priority ladder (#5720)
One ladder decides what workers start: show stopper (`showstopper`, `main-red`, `P0`) > owner order (`owner-order`, `owner-now`, `express`) > project (label of a non-infra project of `projects.toml`: `<name>` / `area:<name>` / `project:<name>`; `core` = game) > high (factory `P1`, `P2`) > nice to have (factory `P3`: no worker starts it, unless it blocks a more urgent task). The `tier-*` labels are no longer used. Code: `tools/runner/prio_ladder.py`. The inbox sets the P-level; its reply to the owner states the rung and a one-line reason.

## Owner-reported bugs (#1626)
The inbox adds the label `owner-reported` to a bug the owner reported himself. Its worker lists ALL causes it found in ONE issue comment line `CAUSES: <n> (<cause>; <cause>)` and shows the REPORTED symptom gone; its reviewer gives FIX when either is missing (both prompts say it: `runner.ACCEPT`, `runner.REVIEW_REPORT`). The closing check (#1343, `runner.finish_issue`) closes it only with that line AND the `LIVE:` proof (docs/tooling issues are exempt from LIVE, not from the cause list); with no line the issue is reopened and goes back to a worker. Test: `tools/runner/test_runner.py` (#1626).

## Inbox for the dot's add_task (#2354)
`needs-triage` IS the Inbox for an issue made by the dot's `ADD TASK` (`tools/file.py issue --label needs-triage`): the inbox role gives it a P-level, an Acceptance list and a lane, then swaps it for `ready-for-agent`. No separate inbox entry exists. Each request id -> issue number -> label state is kept in the private `intake_trace.json` (`tools/runner/intake_trace.py`), the sender gets a `Receipt: request <id> -> #<n> (needs-triage)` line, and an issue from a request with neither `needs-triage` nor `ready-for-agent` for 30 min gets ONE alarm (inspector + dot).

## Labels that keep a lane away (#5068, owner 21 Dec 2026)
One source: `tools/runner/no_lane.py`. Before it, `manual` meant four things and an issue with it looked handled while nobody owned it.
- `manual` = ONLY a step only the owner can do. It MUST have an open owner card (owner to-do item) or owner question at once; no card = it is not manual. `label_rules.findings` lists every `manual` issue with no open card, except one held on purpose (#5195): a `Due:` line still in the future, or a `Blocked by:` line naming an open issue.
- `hand` = an agent outside the lanes works on it: an owner worker tab, the executor, codex, the orchestrator's parked run. Never the owner. A ready `hand` issue that nobody has goes to the executor by the existing task route (`task_trigger.py`: one TASK at a time; with a `Due:` line it waits and goes at the Due time, the same message as `Due-task: executor`). When the owner asked for the report of such a task, write the line `Report-to: owner` in the issue body: its result then goes to the inspector for his chat (#5203); without it the report is only a private file.
- A task that needs a private report (#5945; title `Private report: ...`, or a line that hands the report to the orchestrator, inspector or owner privately, in any of the word orders of `PRIVATE_TEXT`; `no_lane.private_report`) is never started in a lane: a cloud worker cannot deliver it. The start guard (`runner.start_waits`) labels it `hand` and the executor gets it. A task with an open PR resumes as before.
- A lane never takes either: `no_lane.no_lane(labels)`. Everything else is a regular ready task (`ready-for-agent` + lane label).
- `rolling-list` = a rolling list that collects notes (polish backlog, follow-ups, health readings, intake lists); `standing` = a pinned system mailbox (owner questions, desk links, observer feed). Both are outside every task count, never startable, never a blocker, never a finding.
- `not-a-task` (#5344) = the ONE mark of an issue that is not work: standing list, epic, mailbox, record. `tools/file.py` sets it on a new one and the watchdog's tree pass on an open one; `rolling-list` / `standing` stay as the kind of list. The rule is `no_lane.is_task`: every number the owner sees counts tasks only, in five groups that add up: running, can start now, waits for another task, waits for you, later.
- `later` is gone: no shelved work. Over the intake cap a task gets `P3`; a collecting list gets `rolling-list`. Only a true future plan stays on `later`, with a date ("Parked until YYYY-MM-DD") or a `Trigger:` line, outside the counts; `later` over 7 days with neither is a finding.
- Check: `label_rules.findings(open_issues, open_cards, now, since)` (pure; the stuck-item pass calls it). `tools/runner/test_5068_labels.py` fails with the list of files that still test the bare literal `manual`.

## Value gate for agent-opened factory tasks (#5716, owner 24 Dec)
A factory task (no `core`/`game`/`area:game` label) that an agent opens (`tools/file.py issue`, creator `agent`, `retro` or `followup`) shows its value or it does not enter the queue. Code: `tools/runner/value_gate.py`; switch: hygiene flag `value-gate`. This changes the all-tasks-equal order for these tasks only.
- Every such body has `Problem:`, `Gain:` (quality or speed) and `Measured:` (a log, a count or an incident, with its number). One missing = **dropped**: nothing is filed.
- **Stopper** (rung 1 of the ladder: `showstopper`, with a `Reason:` line copied from the `Stopper:` line; `P0` / `main-red` are rung 1 already): a `Stopper: <what stands still>` line, or `P0` / `main-red`. `Stopper: none` / `no` / `n/a` is no stopper line.
- **Proven gain** (rung 4: keeps `P1` or `P2`, else gets one): `Repeated: 3+ times` (the number followed by `times` or `x`), `Target: <number>`, `Check date: YYYY-MM-DD`. Filed with `value:gain` (a stopper: `value:stopper`).
- **Nice to have** (rung 5: `P3`, no worker starts it): anything else is one line on the creator's rolling list; filed as a task only when the list cannot be written. A `showstopper`, `P1` or `P2` the filer gave it is taken off (#5712). The script places the tier; a tier the filer writes is not read.
- At most 5 accepted a day; a stopper is counted and the cap never parks it.
- The cap does not apply while the startable count is under the larger of 5 and two per allowed worker (#6534; unknown count = it applies). The other checks stay. A task parked only by the cap is filed by script (`week_fill.promote`), oldest first, once the count is under that floor, and its list line is marked `TAKEN`. Held, blocked, guard-refused work and anything about money, privacy, secrets, permissions or deletes is never promoted this way; 0 allowed workers files nothing.
- A new alarm, step or setting, or a repair of one, also needs `Why not remove: <reason>`: remove a broken extra before repairing it. This holds for a `Stopper:` line too (not for `P0` / `main-red`); `none` is no reason.
- Not gated: owner orders (`--owner-order`) and owner tasks, game tasks, `needs-triage`, money / privacy / security, script alarms, parts filed with `--creator groomer`.
- The nightly report shows `VALUE GATE (7 days): accepted, parked, dropped` (this machine's filings).

## Evidence rule for new factory issues (#3337, epic #3309)
A new factory (infra) issue names the evidence it fixes: an incident issue, an alarm, or a number from the SCOREBOARD line (#3334). Factory = no `core`/`game` label, the same split as SCOREBOARD.
With none, the inbox gives it the normal low priority `P3` (no `later` label, #5068) and says why in one line ("no evidence named: add an incident, alarm or SCOREBOARD number").
Exempt, never held: `P0`, `main-red`, security, kid privacy, `owner-order` issues.
After one week the SCOREBOARD line shows the factory share of new issues; the baseline is in the PR body (#3592).
Out of scope: closing existing issues (topic 11).
