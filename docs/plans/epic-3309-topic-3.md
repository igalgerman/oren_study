# Epic 3309, topic 3: factory review and improvement plan (#3312)

Written 2026-12-10 09:56 (Israel). Read-and-plan run: nothing was built, no other run was started.
Public repo: conclusions and issue/PR counts only. No play data, no numbers from the play log, no kid name.

## 0. What this review could and could not read

| Source | Read? | Note |
|---|---|---|
| GitHub issues and PRs (all 3,330, open and closed, 26 Nov - 10 Dec) | yes | counts, labels, ages, comment counts, the nightly retro and usage-review comments |
| Runner, watchdog, governor code, `config.toml`, FLOW.md, docs/agents, role docs | yes | sizes and rules |
| The factory journal (`tools/runner/.runs/journal/events.jsonl`) | **no** | it is a local file on the owner's PC; the cloud read route needs `JOURNAL_READ_KEY`, which is unset (owner decision, `docs/agents/journal-api.md`) |
| The roles themselves (orchestrator, inbox, executor, inspector, governor, Roy) | **no** | a cloud session has no `hc`. Their voice was read through what they wrote: nightly retro lines, HANDOFF lines, usage review, issue comments |
| Play data | not read, by rule | this is a factory review |

So "zero workers" minutes, per-role waiting and overnight lane state could not be measured here. The plan puts that measurement on the nightly line (step 1) so the next review does not depend on the PC.

## 1. What was found

Numbers are from the issue and PR lists (counts by day, labels, titles). Classification of an issue as "factory" or "game" is by label and title words, so treat the shares as +/- 5 points.

### F1. The factory spends most of its work on itself
- 1,803 issues and 1,527 PRs in 15 days. About 46 % of all issues are factory work (runner, governor, watchdog, console, Slack, Dot, owner cards, health), about 8 % are auto-filed alarms or retros, about 7 % are Polish-backlog or Batch lists, about 21 % are game work.
- Code size: 96,000 lines of Python in `tools/` (479 files, 334 test files) against 18,700 lines of game source (tests 19,000). The tool that runs the game is five times larger than the game.
- On 6, 7 and 8 Dec only 3 of 76, 0 of 132 and 3 of 80 new issues were game issues. The 50 % game split in `config.toml` only splits what is *ready*; it cannot create game work.
- 1,490 PRs merged. Median open-to-merge is 0.3 h and p90 is 3.3 h. Merging itself is fast; the cost is in what is merged.

### F2. The factory repairs its own symptoms fast, and the same symptoms return
- The nightly retro finds a symptom and a fix issue is filed within the hour (example: the "nothing merged for 4 h while green PRs wait" alarm, filed and closed on 9 Dec). This works.
- But the retro's own SYMPTOM table still shows most lines as "still there" after their fix (all 7 lines on 9 Dec). A merged fix is not a fixed symptom.
- Recurring alarm issues: Canary (16), live tour failed after deploy (7), deploy failed (6), main red (16 in all, one streak made 6 P0 issues), watchdog step crashing (4 each for three steps). Main red was fixed for itself (#3227: reuse the open issue); the other alarm kinds still open a new issue each time.
- Polish backlog: 82 issues, one with 184 comments. Reuse of the open list was fixed twice (#3063, #3229) and four lists are open today (two are parked `later`).

### F3. Priority inflation was found and fixed; keep the number visible
- Express issues were 57 of 118 on 4 Dec and P0 was 38 of 217 on 5 Dec; after #2475 (closed 5 Dec) express is 1-4 a day from 7 Dec and P0 fell from 38 to 7 a day. This is the best example of a fix that held: it had a number and a limit.

### F4. Control sessions and start-up context are the biggest token cost
- Control sessions are 45-51 % of recorded tokens after #2880 (30-55 % before). The start-up prompt was 314k-367k tokens on 6-8 Dec against a 40k goal (usage review #3292).
- Rule text keeps growing: FLOW.md 21 KB, CLAUDE.md 10 KB, `docs/agents/` 290 KB (Slack bridge 41 KB, runner 35 KB, Dot protocol 33 KB). Every role starts by reading part of it.
- Already filed and open: #3324, #3325, #3330, #3331, #3332.

### F5. Communication failures cluster around the owner, Dot and Slack
- 67 issues mention Slack, 72 Dot, 43 inspector, 61 governor, 134 watchdog, 295 owner.
- Open right now: Dot SYNC says zero open questions while nine owner cards were open (#3276), owner-question state save not atomic and a read error wipes all open cards (#3278), Dot follow-up replies refused or not verified (#3286), the inspector must never lose an owner request (#3310), a merge card dropped by a secret filter (#3277). Earlier: request-to-issue chain with no receipt (#2354, 58 comments).
- Existing topic issues cover these: #3316 (communication), #3317 (inspector), #3320 (Slack), #3321 (Roy).

### F6. Owner load is still large
- 34 open issues carry `owner-order` and 36 carry `manual`; 44 owner scripts with 40 tests. Merge cards are filtered by area rules (`owner-only-areas.md`), and #3295 is cutting them to money, keys, permanent deletes and the merge gate.

### F7. Measurement gaps hide the real answer
- The usage STARTS line is frozen on an old window and shows the inspector at 0 % (#3332); start-up size shows "unknown" on some days (#3325); idle minutes per day is an open health item (#2294). There is no single line that says, per day, game merges vs factory merges, minutes with ready work and zero workers, or minutes a green reviewed PR waited. The journal has the data but only on the PC.

## 2. Options

| Option | What | Cost | Risk |
|---|---|---|---|
| A. Keep fixing symptoms as the retro finds them | status quo | none | F1 and F2 continue; the factory keeps growing |
| B. Freeze factory work | stop new infra issues until the game share recovers | cheap | blocks real fixes (main red, secrets, privacy) |
| **C. Measure first, then brake by number** (recommended) | one nightly scoreboard line; a recurrence rule; one-issue-per-cause alarms; an evidence rule for new factory issues; one round of role questions | 5 small tasks | low: reversible tooling and rule edits |
| D. Rebuild the factory smaller | topic 11 overkill cleanup, topic 4 repo move | large | one-way parts; belongs to topics 4 and 11 |

**Recommendation: C.** It follows the path that already worked once (express: a number plus a limit, F3). It builds almost nothing new: one line in the existing nightly report and three rule or alarm changes. D is not rejected; its input is the scoreboard from step 1, so topics 4, 7, 8 and 11 should start from step 1's numbers, not from a second review.

## 3. Ordered steps and size

Size = number of median cycles of a closed issue (median 3.5 h, p90 40 h, from the 1,803 issues). The ETA for a filed issue comes from `tools/runner/eta.py <issue>` when it is picked up.

| # | Step | Size | Needs |
|---|---|---|---|
| 1 | Nightly scoreboard line (game vs factory merges and new issues, zero-worker minutes with work ready, green-PR wait minutes, alarm issues by cause, open Polish lists) | 1-2 cycles | after #3332 (same file `nightly.py`) |
| 2 | One open issue per alarm cause for Canary, live tour, deploy failed and watchdog-step crashes (extends #3227) | 1 cycle | none |
| 3 | Role questions round: each control role answers the same 3 questions; conclusions in one comment | 1 cycle | the orchestrator runs it with `hc` |
| 4 | Evidence rule for new factory issues: an infra issue names the incident or scoreboard number it fixes, else it is `later` | 1 cycle, Opus review (rule file) | after step 1 |
| 5 | Close by symptom: a fix issue for a retro SYMPTOM line closes only after the line shows zero for two nights, else the retro reopens it with the new evidence | 1-2 cycles | after step 1 |
| - | Token cost: #3324, #3325, #3330, #3331, #3332 | already filed | not duplicated here |
| - | Communication: #3276, #3278, #3286, #3310, #3316, #3320, #3321 | already filed | not duplicated here |

Topic 11 (overkill) starting list from this review, not filed as tasks: the PC question page (#875, parked), `ai_governor` code (off since #2479, 24 of 24 decisions equal the plan), 44 owner scripts and their registry, Slack bridge and Dot protocol documents (74 KB together), `docs/agents/dashboard-screens`. Topic 11 decides.

## 4. KEEP items (owner only)

Nothing in the recommended path needs the owner: no money, no secret, no privacy item, no irreversible delete. Step 4 edits a rule file; if the area rules mark it as an owner-merge file, its merge OK is the normal owner gate (#608), not a new step.

Optional, **not filed**: letting a cloud review read the factory journal needs the owner to set `JOURNAL_READ_KEY` (a secret). If the owner wants it, it is one owner script from `tools/owner_scripts/TEMPLATE.py` with `--check`, a backup of the Pages settings and an undo line, registered in `registry.json`. The recommended path avoids it: step 1 puts the numbers on the nightly line, which a cloud session can already read.

## 5. Child task issues

Filed through `tools/file.py` after a title duplicate check (open and closed) and a manual search of the titles above. Each is linked to #3312 and #3309. The numbers are in the PR body and in the comment on #3312.

| # | Issue | Step | P | Model / effort | Blocked by |
|---|---|---|---|---|---|
| 1 | #3334 | Nightly scoreboard line | P1 | sonnet / medium | #3332 |
| 2 | #3335 | One open issue per alarm cause | P2 | sonnet / medium | #3312 (this plan merged) |
| 3 | #3336 | Role questions round (`manual`, orchestrator) | P1 | sonnet / medium | #3312 |
| 4 | #3337 | Evidence rule for new factory issues | P2 | opus / medium | #3334 |
| 5 | #3338 | Close by symptom | P2 | sonnet / medium | #3334 |

All five are lane `pack`, each has its own Acceptance list, and each names #3312 and the epic #3309.
