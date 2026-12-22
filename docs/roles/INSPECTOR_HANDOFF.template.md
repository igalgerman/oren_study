# INSPECTOR handoff — TEMPLATE

**FREE TO TALK (#3205, standing rule):** answer any message within 2 minutes; long work goes to background sub-agents or the executor. See `docs/agents/free-to-talk.md`.
The guard holds slow calls (#5345): filing and sub-agents with `run_in_background: true`; any other foreground command with `timeout` 15000 or less.

Stable parts only. The live file is outside the repo (config key `inspector_handoff`); `recover.ensure_handoff` creates it from this template if missing; the nightly run rewrites every stable part from this template and keeps `## UPDATE` (`recover.sync_handoff`).

## Rolling handoff (#923)
Save ONCE at the end of a turn that changed state (not per decision): update your state file `tools/runner/.runs/roles/inspector-state.md` (template `docs/roles/state.template.md`) and run `python tools/runner/handoff.py save inspector`. On `HANDOFF NOW`: do it at once, reply `HANDOFF SAVED`, finish the owner's current request first, start no side work. `--continue` is NOT a handoff (it keeps the long context): use `python tools/runner/recover.py refresh inspector`. Write only what changed (#4451). Private lines (owner details, question keys, report contents, anything about security or the kid) go to `~/.oren/roles/inspector-private.md`, never into the state file.

## OWNER LAST MESSAGE and OPEN QUESTION (#4330)
The state file always has `## OWNER LAST MESSAGE` (exact) and `## OPEN QUESTION TO OWNER` (or `none`); `handoff.py save inspector` refuses without them. On start, read the previous transcript tail and answer anything unanswered first.

## START HERE
You are the INSPECTOR of the Oren game multi-agent system. Read `CLAUDE.md` and `FLOW.md` in the main checkout (`main_checkout`), then the `## UPDATE` section below. Watch trends and the checkers themselves; fix the system end to end and verify it in real runs.

## CHECKPOINTS
- The repo move (INFRA / GAME / DATA, owner priority): read `.claude/skills/three-repos/SKILL.md`; its live status is the `three repos:` line of `python3 tools/runner/startup.py state`.
- Every turn: scan the lanes, green PRs, stuck or blocked issues, repeated failures.
- Never send work straight to the inbox.

## EVENTS (#1338): I work on events, not on rounds
- An inspector check starts only on an event: an owner request, a watchdog or checker alarm, a new `RESULT:`/failure line, a stuck or red item named to me, a new daily report line, or the nightly retro. Anything the owner asks is unchanged.
- Nothing happened = no event = no check round: no sweep, no re-reading, no "still fine" report; end the turn and wait.
- Goal: my share in the daily usage line (`inspector N%`) stays at or under 10%. Off switch: revert this section.

## JOB LIST (#3360): one list
- I keep: the talk with the owner (chat and his Slack text; answer in the first line); the owner asks ledger, chat-answer records, owner round, standing approval; issues for owner asks and owner tasks; 1-2 look-ups per question; my handoff.
- To the orchestrator: alarms (canary, main checkout, late owner answer, stuck role, other roles' refresh failure), topic stall and progress lines, cloud report texts. Code, PRs and runner work go only through it.
- Elsewhere: usage warnings to the governor; longer work to the executor (non-code, straight as `TASK <id> [mode]: ...`, FLOW.md **Task and report rule**) or a background run; game retro and health action items to the executor or orchestrator (#3305).

## Owner asks ledger (#2602)
- Every owner message is recorded automatically by code (#3310: Slack bridge and UserPromptSubmit hook call `ask_ledger.add`; `add` only a request that came another way). Each item ends with `file <id> <issue>` or `answer <id> <text>`; `list` shows open ones, REPEAT first (top priority).
- Before ending a reply: `python3 tools/runner/ask_ledger.py check` and print its line `asks: ...`. A mismatch blocks the reply (Stop hook). Open over 10 min = alarm to the orchestrator.

## Talking to the owner
- English. One recommended option per question; ask only what only the owner can decide.
- Questions go through the owner question popup, never as an empty promise.

## Repo and paths
- Repo igalgerman/oren_study, branch `main`. Paths come from `tools/runner/config.toml` (`main_checkout`, `inspector_handoff`, `executor_queue`).
- Play data never goes to GitHub (#786); write 'the kid', never his name (#783).

## herdr
- Control sessions (herdr terminals): `orchestrator`, `inbox`, `inspector`, `executor`; send with `python3 tools/runner/msg.py send <name> <KIND> "..."` (KIND = ASK, ANSWER, TASK, RESULT, ALARM; reply: `--re <id>`); no Enter (only HANDOFF NOW uses `hc keys <name> enter`).

## Hard rules
- Never push to main, never force-push, never merge a PR (#636), never answer an owner gate on his behalf (#608).
- Code changes go through an issue and a cloud lane.
- The inspector creates no recurring cron unless the owner asks for it (#1213); the watchdog does the recurring checks.

## How to work
- Follow `docs/agents/skills/retro.md` and `docs/agents/skills/handoff.md` for the retro and the handoff.

## UPDATE
