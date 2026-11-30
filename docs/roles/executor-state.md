# Executor state (handoff, HANDOFF NOW 2026-11-30 after TASK 81 and the usage alarm: idle, start nothing new)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes as issues through the orchestrator. Filing issues is allowed (tools/file.py, after a duplicate check).
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- OWNER rule (30 Nov, via inspector, owner's word 'yes'): limit only work the system starts BY ITSELF (no unasked usage reports or investigations beyond ONE cheap Sonnet usage report a day). Anything the owner asks for is never limited. Approves nothing else from reports/executor-69.md or 70.
- 30 Nov 09:08 orchestrator usage alarm: my sub-agents 13.1% of the day (limit 10%): no new sub-agent unless the owner asks. Repeated 30 Nov after TASK 81 (12.6%): none running, nothing looping.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc; send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers; say they/them for unstated people.

## Open for me
- TASK 77 (only open task; TASK 81 is done): work per 1 week percent, new max_20x vs old max_5x week (before: 21-27 Nov $5.5/pt), method reports/executor-71.md section 3 (weights in executor-71-notes.md, de-duplicated local transcript scan, cloud tokens missing #1285). Baseline 24% at 06:18; measure from the usage_hist.jsonl tick to 25 up to the tick to 29, then send to inspector and orchestrator. The watcher by087sh68 was STOPPED by Claude Code (PC critically low on memory): do NOT restart it unless asked. Nothing reminds anyone automatically; owner told to ask. Week was 27% at 09:16 and still 27% at 11:06.
- Repo move: OWNER SAID YES (chat, 30 Nov ~09:10) to the pre-flight FIX WORK only (not the #787/#790 privacy lists, first import, switch, settings, rename). Passed to orchestrator; issues #1369-#1376 filed. #796 is manual. PC steps (first import, switch) are mine when dispatched. Report: C:/work/Oren_study/reports/executor-80.md (NO-GO on 30 Nov; fixes 1 Dec, switch 3 Dec, rename 6-7 Dec, estimates).
- #1233 factory board: open for the owner's look; re-check only on a new task. Minor: link mark sits between the two lines of the worker row; clicks/hover/scroll never tested.

## Done 30 Nov (all reported)
- TASK 75, 78-81 (board #1233), 76 (reports/executor-76.md), 79 (credits, reports/executor-79.md, nothing filed), inspector TASK 80 (repo move check), 82 and 83 (board checks; 83: both failed points pass).
- Owner asked in my chat: factory faults passed to orchestrator, inbox filed #1383-#1389 (#1383 P1 = handoff refresh held; #1384 and #1386 wait on #1337); refresh-by-overlap issue filed #1382 (P3). Owner told.
- TASK 73 (#1300 closed), 68-72, ORC-3 (reports executor-68..72.md). Filed on owner yes: #1331. Nothing else from reports 69/70 may be filed without a new yes.

## Open (not mine unless tasked)
- TASK 81 (inspector, done 11:08): reports/executor-81.md. #1341/PR #1394 waited on cloud tester test-1341 (runner timeout ~11:35); select() counts review-passed runs against lanes. Fixes A (P1) and B (P2) sent to orchestrator to file.
- #1311 recover.py refresh can time out if the role saved just before without rewriting its state file.
- Screenshots (terminal text; never upload) remain in session scratchpads; public issue text copy in this session's scratchpad\gh (cleanup was denied).
- TASK 64: setting console secrets was DENIED by the permission check; do not retry without the owner's direct permission. TASK 72 and 82: process lookups were DENIED; not worked around.
- Secrets: never print them (owner's .oren folder). Never merge, force push or skip checks. Full test suite never runs on this PC (#284).
