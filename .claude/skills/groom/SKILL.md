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
- Every Saturday night a full pass over all tasks (rule 26). Tasks 3 or more deep in a blocked chain wait (rule 36), except P1, protected and owner tasks; a first task that blocks many others is flagged.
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
