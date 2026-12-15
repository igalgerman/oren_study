# Epic 3309, topic 1: factory panel and console, full redesign (#3313)

Planning run: 2026-12-10 (read-only, with the strongest model). Put on main by #4081 (2026-12-14).
Public repo: conclusions only. No play data, no numbers from the play log, no kid name.

**Where this text comes from.** The planning run wrote its plan file into the private reports folder of the owner's PC, and the file never reached main (found by the gap check of 14 Dec, comment on #3313). This file is rebuilt from what is on GitHub: the issue text, the plan summary and the child list posted on #3313 on 10 Dec, the owner order of 10 Dec, and the gap check of 14 Dec. The original plan's per-step size table was not kept; every child issue carries its own effort label instead. Where this file and an issue differ, the issue is right.

## 1. What was found (10 Dec)
- The owner's complaints were: panel numbers that are wrong or old, alarms that stay on screen after they ended, no way to see why a number is what it is, a console that is a wall of text, questions that open by themselves on the PC and live in several places, and a journal that is hard to read.
- Root cause of the wrong numbers: several builders computed the same numbers separately (panel, console, lane line), so they could disagree.
- Root cause of the unreadable console: eight tabs, text instead of icons, and every old event shown.

## 2. Options
1. Patch each screen where it hurts. Cheap, but the numbers keep disagreeing and the console stays a wall of text.
2. **One snapshot, two screens (recommended).** One builder feeds the PC panel and the console, so both show the same six icon tiles with the same numbers.
3. Rebuild the console as a separate app. Too large; the console already has its own site and database.

## 3. Recommendation: one snapshot, two screens
- Six tiles (waits for you, workers now, can start, done today, health, week budget), each with an icon, one big number, two words and a state. Every number says why (hover on the PC, tap on the phone) and opens a list (at most tile, list, item). Health lists only what is true now, so an old alarm cannot stay.
- One list for everything that waits for the owner (questions, merge approvals, to-do steps), all at once or one by one. Each card has the recommended answer, why, why it needs the owner and was not approved automatically, what it blocks, and an ask-AI entry. A click on a question in the panel opens a dialog to answer it there. Nothing opens by itself on the PC.
- The journal is a timeline: workers, allowed, can start, blocked, merges and problems on one time axis, a card for any moment, filter chips.
- Removed along the way: the PC question page and its push path, the eight console tabs, the extra counters, the alarm text table.
- All text of the panel and the console is Hebrew, right to left (owner order of 10 Dec).
- Design rules: `docs/console/DESIGN.md`. Visual proposal with invented data: `docs/console/mock.html`.

## 4. Ordered steps (child issues, filed 10 Dec)
| Step | Issue | P | Waits for |
|---|---|---|---|
| Remove the PC question page and every automatic popup | #875 | P1 | first |
| One factory snapshot for panel and console; every number says why | #3397 | P1 | |
| Panel refreshes on change, shows data age | #3398 | P2 | |
| Every owner question says why, and why it needs the owner | #3399 | P1 | #875 |
| Health shows only what is true now | #3401 | P1 | #3397 |
| Journal sample every 5 minutes | #3402 | P1 | #3397 |
| Console design guide and mock | #3400 | P1 | |
| Console home with six icon tiles | #3403 | P1 | #3397, #3400 |
| "Needs you": one list, one card shape | #3405 | P1 | #3403, #3399 |
| "Needs you" one by one | #3406 | P1 | #3405 |
| Journal timeline, bands and moment card | #3407 | P1 | #3402, #3406 |
| Timeline filters and plain sentences | #3408 | P1 | #3407 |
| Work, done today and health screens; old tabs removed | #3410 | P2 | #3408, #3401 |
| Ask AI on a card | #3411 | P3 | #3410 |
| Panel redesign | #3404 | P1 | #3401, #3398, #3402, #3403 |
| Answer a question in a panel dialog | #3409 | P1 | #3404, #3399 |

The epic #3313 stays open; #2756 and #2869 get no new work and close on their live proofs inside these tasks.

## 5. Owner-only (KEEP)
Only the normal merge OK on the pull requests that touch the approval path. No owner script was needed. Turning on Ask AI makes the inspector session answer questions, which is paid use; that stays the owner's decision (see #4081).

## 6. State on main (gap check, 14 Dec, and #4081)
All child tasks above are merged except what is listed here. Open follow-ups that already have issues: #3960, #3956, #3464, #3459, #3648, #3727 (panel numbers), #3373 (reason for zero workers), #3611 (answer in the panel dialog), #3737 and #4034 (card text), #3842 and #3735 (titles, projects screen), #3736 and #3738 (timeline), #3378 (dead config line), #2756 and #2869 (live proofs).

Closed by #4081:
- Ask AI is off by default; its entry is hidden until the switch (`console_msgs` in `tools/runner/config.toml`) is turned on, so no question waits for a reply that cannot come. Turning it on is the owner's decision.
- The two 24 h strips (console home, panel) read the same samples (the journal's 15-minute buckets) and show the same numbers, with a test.
- This plan and the mock are in the repo.
- Agent alarm names shown to the owner are Hebrew (`tools/runner/alarm_names.py`).
