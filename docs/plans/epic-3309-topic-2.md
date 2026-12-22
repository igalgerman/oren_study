# Epic 3309, topic 2: the game, improvement plan and new content plan (#3314)

Planning run: 2026-12-10 (read-only, with the strongest model). This file: written 2026-12-22 00:37 (Israel).
Public repo: conclusions only. No play data, no numbers from the play log, no kid name.

**Where this text comes from.** The planning run saved its plan in the private reports folder of the owner's PC, and that file is not on GitHub. This file is rebuilt from what is on GitHub: the plan summary and the child list posted on #3314 on 10 Dec, and the ten child issues. The play log was not read again. Three parts are therefore not the original text, and each says so where it stands: the findings (section 1), the rejected options (section 2) and the sizes (section 4). Where this file and an issue differ, the issue is right.

## 1. What was found
The summary on #3314 lists tasks, not findings. These are the gaps in the game and its tools that the child issues state or were filed to check.

- **The play log reader could be wrong about who played.** A desktop browser zoomed below 100% looked like an automated session, and a session where an adult tries the game had no mark. Conclusions about the game need this right first (#3387, #3388).
- **Many recent game changes had not been checked in real play.** Nothing listed them, and nothing said when there was real play to check them with (#3390).
- **No test covered short desktop windows or browser zoom,** so screens that scroll, cut content off or hide the main button there went unseen (#3389, #3391).
- **Existing games were hard to find.** The coding maze, picture sudoku, maze and memory game were not in the thinking games hub (#3392).
- **The pace could hold back a kid who is ready for more.** A math world's boss could not be tried early, and nobody had checked that every reading and number drill levels up to the top (#3393, #3394).
- **Little new content was needed.** One new thinking game from the roadmap of #2208, and a story step that opens the story shelf with unread stories first (#3395, #3396).

## 2. Options
The 10 Dec summary records only the recommendation. Options 1 and 3 are written here for comparison.

1. Content first: build many new games and missions now. The kid sees more at once, but it adds to changes nobody has checked in real play, and it overlaps the quest slices of #3175.
2. **Check first, then a little content (recommended).** Make the play log reader right, check the recent changes in real use, fix the fit of the screens, show what already exists, then add a small amount of new content.
3. Fixes only, no new content. The safest, but it leaves out the new content plan the owner asked for.

## 3. Recommendation: check first, then a little content
- Measure right before deciding: the reader and the marks in the log come before any conclusion about the game.
- Show before building: the hub gets games that already exist before a new one is made.
- Let the kid move faster by choice: an early boss and working level-ups, with no failure screen and no new setting for the kid.
- New content is one game and one better use of the stories that exist. The quest content stays in the slices of #3175 and is not repeated here.

## 4. Ordered steps (child issues, filed 10 Dec)
Size: S = under one median issue cycle, M = 1-2 cycles, L = more than 2 (median cycle about 3.5 h, from the topic 3 plan). The sizes were set for this file from each issue's scope and effort label; they are not the planning run's own estimates and not measured times.

"P" is the level at filing. All ten issues name #3314 and #3309, and have their own Acceptance list, one lane, and model and effort labels.

| # | Step | Issue | P | Lane | Model / effort | Size | Blocked by |
|---|---|---|---|---|---|---|---|
| 1 | Play log reader: a zoomed-out desktop browser counts as real | #3387 | P1 | pack | sonnet / medium | S | - |
| 2 | Play log: adult try-out switch; touch, mouse or pen | #3388 | P2 | core | sonnet / medium | M | #3387, #3249 |
| 3 | Fit test: short windows and three zoom levels | #3389 | P1 | core | sonnet / medium | S | - |
| 4 | Seen-in-play list with an automatic note | #3390 | P1 | pack | sonnet / high | M | #3387 |
| 5 | Every screen fits a short window; full screen from the start tap | #3391 | P1 | core | opus / high | L | #3389, #3300, #3301 |
| 6 | Thinking games hub shows the existing puzzles | #3392 | P2 | core | opus / high | M | #3241 |
| 7 | Math journey: try a world's boss early | #3393 | P2 | core | opus / high | M | - |
| 8 | Every reading and number drill levels up to the top | #3394 | P2 | core | opus / high | M | - |
| 9 | New game: four in a row | #3395 | P2 | core | opus / high | L | #3389, #3392 |
| 10 | Day path: a story step opens the story shelf | #3396 | P3 | core | opus / high | M | #3126, #3182 |

#3396 was raised to P1 on 13 Dec, only to finish it in the next free lane.

## 5. Owner-only (KEEP)
- **Canary cookie script** (part of #3390): declined by the owner on 11 Dec and removed from the pull request. Nothing to run.
- **Owner step "K2"**: #3391 asks the orchestrator to file it once #3391 is live. Its text is only in the private plan on the PC, and a search of the issues and of the owner script registry on main found no issue or script for it. The orchestrator reads K2 there and either delivers it as a ready script (backup, `--check`, undo) or drops it.

## 6. State on main (2026-12-22 00:37)
All ten child issues are closed and their pull requests are merged:

| Issue | Pull request | Issue | Pull request |
|---|---|---|---|
| #3387 | #3439 | #3392 | #3721 |
| #3388 | #3575 | #3393 | #3581 |
| #3389 | #3440 | #3394 | #3812 |
| #3390 | #3475 | #3395 | #3814 |
| #3391 | #3614 | #3396 | #3887 |

Two things are still open besides K2. No issue was filed for them here; they are handed to the orchestrator in the result comment on #3314.
- The kid-facing steps #3391 to #3396 have no line in `docs/agents/seen-in-play.md`, so a play review is not asked to check them. That is the main point of the recommendation. Fix: add one `waiting` line for each.
- #3387 asked for one run of the reader on the stored data. Its worker had no read key and reported it as not run, and the issue has no later note of a run.
