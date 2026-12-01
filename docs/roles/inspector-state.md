# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 2026-11-30 night (read this first; replaces earlier notes)
- Owner asked for an inspector restart and left for the night. After the restart say one short line; do not re-ask. No open question (check with owner_q.py open).
- Owner priority tonight: get the fixes in, usage saving first.
- Order: saving work (#1383 #1334 #1466 #1337 #1331 #1478, the 4 findings of reports/executor-89.md, #1335) BEFORE the API review lane #1460 (blocked, PR 1462). Then #1464 (credit panel), #1465 (governor ignores credit reviews).
- #1460: owner chose this PC; as soon as possible; runs until credit is used, no pacing, then back to the plan; same fallback mid-review and on a bad key. Key saved by owner. Needs owner merge OK later. The credit does not cover Claude Code. Grants expire 22 Dec 02:00 and 28 Dec 11:30 (Israel); next 29 Dec.
- Safety stop 45 percent until Tue 1 Dec 05:30 (owner ran the script), then 51, 65.
- #1483 usage review: first 3 Dec then weekly, one Opus medium agent; not built yet. If not built by 3 Dec, send it as an executor task.
- Analysis tasks like usage reports: Opus medium, not Sonnet.
- #1007: one tester start allowed after 05:30. #1450 merged. #1451 to #1457 filed from the log review.
- #1335: agents prepare a script; the owner applies. Owner rule: changes the owner applies come as scripts.
- Pending after the tablet is used: T1 (meal pause, #1434) and T3 (end of the 30 Nov evening, #1444). Owner to-do: tablet zoom Ctrl+0. No timer or watcher for these.
- Morning, the owner will ask: which saving changes merged; is the review lane ready.
- HANDOFF NOW received from the orchestrator at night; nothing new started after it. GitHub upload of these notes was failing ("no main sha"): the local file is the current one.

## Owner style
- Owner writes English or Hebrew; reply in English, short, plain words, issue numbers explained.
- Times: copy from `python3 tools/runner/israel_time.py` (#1092), ETAs from `tools/runner/eta.py` (#951).
- Questions one at a time with NUMBERED choices. Prefers automatic over manual. No timers unless asked.
- Owner-reported problem = issue (express) and hand to the orchestrator in the same turn.
- File with `python3 tools/file.py issue` (#956). Get addresses with hc ls before sending (they change on refresh).
- `handoff.py save inspector` uploads the file tools/runner/.runs/roles/inspector-state.md and ignores stdin: edit that file, then run save.
- Morning, tell the owner (from the orchestrator, not yet checked by me): #1335 prompt-shrink script is ready, nothing applied; owner runs C:\Users\97254\miniforge3\python.exe C:\work\Oren_study\reports\executor-90\apply.py (undo: --undo). Estimate 64k to 54k; the below-40k target is not met.
- #1335: the owner ran apply.py 30 Nov about 23:58, DONE 16 files (undo: same command with --undo). Nothing left to tell about it. Saving applies after window restarts; the real size is not measured yet.
- #1483 (from orchestrator): weekly usage review merged and on in config, first run 3 Dec 09:00. NOT confirmed that the running watchdog loaded the new code; do not tell the owner it is verified live.
- 1 Dec 07:xx: owner approved in chat merges 1490 (merged), 1462 (lane stays off; fix its 2 review notes before turning on, queued), 1499, 1505, 1494. Night pause: executor comment on 1491; orchestrator asked to file the fix. #1491 alarm text still open.
- 1 Dec 07:08: owner showed the API billing page in chat: auto-reload is off. Lane still waits for 1511 before it is turned on. Token check 1512 sent to executor.
- 1 Dec: owner approved queueing the small fixes on 1512 plus the misleading alarm figure (sent to orchestrator). Group FYIs to orchestrator; skip no-action ones (25 percent of its wake-ups are inspector).
- 1 Dec 07:3x owner decision: lane floor 1 day and night (0 max 1 h when more than 7 points ahead; 0 at safety stop). Filed 1516, sent to orchestrator. Also filed 1514 (browser tab popup on restarts).
