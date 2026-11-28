# inspector state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now
- Session ended 28 Nov ~19:00 for a fresh start (long context, usage flag from the orchestrator). Fresh inspector reads this file and the private notes first.
- Role rule: inspector talks to the owner, does at most 2 quick commands, files issues, records owner answers. Everything else goes to the orchestrator, which routes code to the runner and non-code to the executor. Count commands before starting.
- No open owner questions. No PR waits for an owner merge OK.
- No background watcher in the inspector. No automatic checkpoint exists for owner follow-ups.

## Open threads
- #989 (P0, canary: close step broken): express, running at last look.
- #924: auto-refresh of a long idle session. #923 merged. Until #924 merges a long session is restarted by hand (/exit).
- Repo move: #814 done, #854 in PR #987, then #791, #815, switch #796, watch day #797. #926 (two-repo runner) gates the rest.
- Main went red once from a new check plus older green PRs; fix #991 closed. Rule added to #840 (express): rebuild on current main before merge.
- Audio: #994 (express) compares free storage options and prioritises the next-day sentences. Paid option on hold, not to be asked until #994 reports. Executor real check of live audio ordered, no report yet.
- #673: all 23 game ideas approved; inbox to open one issue per idea, top 5 first. Pending.
- Console: #1033 design guide (minimal, Opus) comes first, owner approves one home-screen sample. Then #873 #887 #949 #879 (P1). Telegram dropped: #977 -> push #879, #896 removes it, #874 closed.
- #945 (alarm merging) and #955 (usage attribution) sent to the orchestrator, state unchecked.
- #858 merge: orchestrator triggers executor branch cleanup (no watcher).
- #1035 (other project plan) is later; #1034 closed not planned.

## Decisions
- One dispatcher: all work requests go through the orchestrator. One PR path: executor opens no PRs.
- Owner round style: many items per round, say rounds left, plain yes = yes to all.
- Report-items round: 13 kept, #840 express, #846 #864 #875 #878 P3, #874 and #855 closed, #866 -> console push.
- Live work map (#949) uses zero model tokens per refresh. Published map is a snapshot with a visible time.
- Work estimates must show numbers (rate, queue, steps): #951.
- Retros #671 #672 summarised; simplification issues #1002-#1005.

## Next
- When the owner returns: short status, then offer the next owner round.
- Check: #989, #924, #994 result, the 23 idea issues, audio check report, #1033 sample.
- Keep turns short; usage flag from the orchestrator applies.
