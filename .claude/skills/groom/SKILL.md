---
name: groom
description: The task cleaner's method (#4345, Build 3). The inbox role runs it by itself through the watchdog (tools/runner/groom.py), never by hand - when a task is opened, before a worker starts, at night for changed tasks, and a full pass every week. Use it to read what the groomer and its reviewer do, or when the orchestrator switches it on.
---
# Groom: keep the board clean (inbox skill, run by itself)

Owner decisions of 16 Dec 2026 (they win over design v2, `reports/task-hygiene-design-v2.md`). Code: `tools/runner/groom.py` (engine), `groom_review.py` (second key), `groom_apply.py` (apply, backup log, undo), `groom_events.py` (triggers), `owner_classes.py` (the owner's tasks), `groom_ladder.py` (automatic limits).

## The method (keep it; do not write a new one)
1. **A script gathers the facts**, zero tokens: the world map, the GitHub cache, the run log. The **proof rules run first** (fix e): a merged PR fixes it, an exact twin, a batch with no open member, cited files gone. The AI checks only what is left.
2. **AI check 1** (a fresh read-only Opus session that can read the code, fix a): "if we never do this, who notices?" It writes one decisions file from a fixed menu, each line with typed evidence.
3. **The script checks** every piece of evidence, the group of the task (the script decides, never the model), the caps and the memory.
4. **AI check 2** (a separate fresh Opus session that never sees answer 1) tries to **defend the task**. Both agree = applied, with a backup log and an undo. Otherwise the task stays as it is. Close only when both fail to keep it.

## When it runs (D3)
- When a task is opened (`intake`) and before a worker starts (`prestart`, the next-up window): at least 30 min apart, at most 12 a day.
- At night, 02:00 Israel time: the tasks whose facts changed (rule 25: a script with no AI tokens watches for changes) plus what the event triggers queued (a trigger only queues a task for that night).
- Every Saturday night a full pass over all tasks (rule 26). In every stage (intake, prestart, nightly, weekly) tasks 3 or more deep in a blocked chain wait (rule 36), except P1, protected and owner tasks; the weekly pass flags a first task that blocks many others.
- Skipped when the week budget is tight or the day's token ceiling (4 M) is reached (rule 24). No finished run in 26 h = one alarm (D7).

## The rules it closes by
1 already done in the code; 2 duplicate; 3 the thing it is about was removed or replaced; 4 cosmetic only (need N3); 5 the problem did not happen in 30 days; 6 low priority and nobody started it in 2 weeks; 7 recovers by itself, only with a quoted retry or self-heal from the code (fix c); 8 a newer owner decision made it pointless; 16 an old investigation whose problem is gone in today's data. Rule 13 sets a nice-but-not-now idea aside on the `someday` shelf (agents do not go over it; the owner removes the label to bring it back). Rule 19 folds a small leftover into a task on the same subject. Rule 17 marks importance (High / Medium / Low; a task that helps 10 others moves up). Rule 23: closing a task releases the tasks that waited on it.
- A released polish list that waits for an open issue holds its lane's only slot (#3649, folded in here): the script, not the model, proposes RELEASE-SLOT (ready-for-agent off, `blocked` on); after the reviewer agrees, `parked.py` releases the lane's next due list and gives this one ready-for-agent back when its blockers close (#1708).
- Fix (b): "no harm shown" (H0) never closes a task by itself; H0 with N3 is cosmetic only (rule 4); other H0 tasks go to the shelf or are listed as unsure.

## Who may be touched
- Running tasks (D6): never. Money, privacy, secrets, the kid's safety (D5): looked at, never closed.
- The owner's tasks and game tasks (D4): a close is a question to him, at most 1 a day and 5 a week, the costliest first; no answer = keep; never asked twice. A rewrite or split of his task keeps his words in full under "Owner's words" (fix d: the whole parent chain is walked to find his tasks).
- Game tasks (rule 18): rules 1-3 apply, rules 4, 5 and 6 do not; only the owner decides a drop.
- A task the owner kept or reopened is not suggested again unless it changes (rule 22).

## Every action
- One comment with the marker `(groomer)`, the evidence and how to undo; one line in `.runs/groom_log.jsonl` with a snapshot (rule 15) and a ready restore script `.runs/groom_restore/<run>.sh`; one line in the next daily owner summary.
- Undo: `python3 tools/runner/groom_apply.py undo <issue> | --run <id> | --day <date>`; the owner's reply "undo <n>", "drop <issue>" or "keep <issue>" goes through `python3 tools/runner/groom.py reply "<his words>"` (only his own words, read by the session that reads his channel).
- After each run one line: closed, reopened, merged. More than 1 in 10 reopened = closing stops until the rule is fixed (rule 14); `python3 tools/runner/groom.py resume-closes`.
- Switch: `groom` in `.runs/hygiene_flags.json` (off | shadow | on); it lands off.

## Hygiene at intake and before a start (#4485, Build 2b; script `tools/runner/task_hygiene.py`, zero tokens)
- Stage 1, when a task is opened (inside `tools/file.py`, switch `intake-rules`): rule 10 the line `If never done: <what goes wrong>` (no line = not opened); rule 21 a near-same CLOSED task refuses (reopen it, closed tasks can be reopened), a near-same open one is a hint; no tiny tasks (under 2 Acceptance points and 40 words: add to an open task's checklist or `/batch`); tidies the text, sets a priority if none; writes the card (rule 37: Wrong, Done when, Related, Files, Tried; 900 characters at most, `<!-- card -->` at the end of the body). Money, privacy, secrets, kid-safety and the owner's own tasks are never refused (a hint instead); alarm texts always open. Switch `measured` (on, #4916): an agent's area:factory issue needs a line `Measured: <a rate, a count, a failing run, or a #issue / PR / run reference>` (or `Evidence:`), else it is refused; owner, P0, main-red, followup, goal children, needs-triage (the Dot) and machine creators are exempt.
- Stage 2, before a worker starts (a pick, switch `prestart-rules`): the light check (rule 12: done, duplicate, gone) NEVER closes; a hit, a big task (effort high), an old one (60 days) or a doubtful one is queued for the groomer's two-AI check (the pick waits 30 minutes at most, and only while `groom` is on). Rule 30: P3 + effort high = shrink or shelve before a worker starts; the owner's task is asked first; money/privacy/secret/kid-safety are looked at, never shelved. `task_hygiene.prepare` refreshes the card lines just before the start.
- Both switches land `log` (the would-be is printed or logged, nothing refused, held or written); `off` = as before; the orchestrator turns them `on` in `.runs/hygiene_flags.json`.

## Board upkeep rules (#4486, Build 3b; script `tools/runner/board_rules.py`, zero tokens; switch `board-rules`, lands off)
The script only PROPOSES (source `script`); every close, merge or edit then takes the groomer's two keys (evidence check, Opus reviewer) with the backup log and undo, and the groomer's own mode (off | shadow | on) decides apply or shadow.
- Rules 28 / 9 / 20 (merge): one task per shared root cause (a body line `Root cause: <text>`), at most 5 problems in one task (the survivor, the oldest, counts). Rule 28 is newer and wins: a task with a root-cause line is grouped ONLY by it. Rule 9: small tasks (2 points or fewer, 150 words or fewer) on the same screen or tool (the first file the task names). Rule 20: review follow-up notes by subject (the file the note names); a cosmetic note (`FINDING: 5` or a cosmetic word, no finding of level 1-4) is dropped (a close for rule 4, cosmetic only, with a quote). A stuck item (blocked, running, waits on an open task, has an open PR) is taken out so the rest can go. Owner, game, protected tasks are never merged by the script.
- Rule 27 (noisy alarms): raised 10 or more times, older than 30 days by its real age (`born` in `.runs/alerts.json`, stamped at the first raise), not acted on in 30 days (the orchestrator runs `python3 tools/runner/alerts.py acted <rule> [subject]` when it handled an alarm; that restarts the 30 days). Never idle, usage/budget/money, privacy, secrets, kid-safety, SOS, main-red (`alerts.never_removed`). Listed first (one line to the orchestrator), removed the day after if it still qualifies (`alerts.remove_rule`), then its tasks (label `alarm`, rule name in the title) are closed through the two keys.
- Rule 32 (due date moved 3+ times): the script counts the changes of the `Due:` line (state `board.due`). An owner task is raised one step (P0 stays P0), never asked, shelved or closed. Other tasks: the proposer is asked what is left; done = close with proof, nothing harmed = shelf (harm H0 only), only if something really breaks = one step more urgent.
- Rule 33 (check after a date): write two lines in the task, `Check after: YYYY-MM-DD` and `Pass when: python3 tools/<path>/test_*.py [args]` (a read-only test; never `tools/owner_scripts/`; only tasks by the owner or the App bot are read; exit 0 = pass; exit 3 + `Judge: yes` = ask an AI; anything else = fail). `date_check.py` runs it on the date: pass = a close proposal (two keys); fail = the task opens again with what is wrong. No `Pass when:` line = pass/fail is not clear = it stays a task.
- Rule 34: a task with 10 or more comments gets a note on top (`<!-- state-note n=<comments> -->` ... `<!-- /state-note -->`), replaced when a new comment arrives. The rest of the text is untouched.
- Rule 35: a status script edits its one comment with `tools/runner/status_comment.py` (`post(gh, issue, key, text)`): never a second comment; the history goes to `.runs/status_comment_log.jsonl`.
