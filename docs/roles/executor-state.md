# Executor state (handoff, 2026-11-30 09:18: TASK 83 DONE and reported; idle. No new sub-agents unless the owner asks. TASK 77 watcher by087sh68 was STOPPED by Claude Code for low PC memory: do NOT restart it unless asked; measure later from usage_hist.jsonl once week >= 29)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- OWNER rule (30 Nov, via inspector, owner's exact word 'yes'): limit only work the system starts BY ITSELF: the executor starts no usage reports or investigations nobody asked for, beyond ONE cheap Sonnet usage report a day; the inspector does no extra check rounds when nothing happened. Anything the owner asks for is never limited. No code change; undone on the owner's word. It approves nothing else from reports/executor-69.md or 70.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc; send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers. The owner continues in the inspector.
- Orchestrator 30 Nov ~05:52: my sub-agents took 14% of today (limit 10%): no new sub-agents.
- Freeze of ~06:02 was lifted 06:04 (owner, via orchestrator). (Older freeze/restart notes: done; tasks 75, 77-81 came after the restart.)

## Tasks (orchestrator go, 30 Nov ~06:16, after the restart)
- TASK 75 DONE 06:20: board reinstalled, docked, seen on screen, refreshing; LIVE line on #1233 (open while #1327 open). lanes row unknown (no lanes.json without a local lane).
- TASK 77 RUNNING: baseline taken 06:18 at week 24% (step to 24 was 29 Nov-30 Nov 05:58). Measure from the usage_hist tick to 25 up to the tick to 29 (4 full points), method of reports/executor-71.md + notes, then send to orchestrator and inspector. Background watcher by087sh68 lives only in the OLD session: after a refresh/restart start it again (background loop: every 600 s read week_pct in tools/runner/.runs/usage.json, exit at >= 29). This is the ONE thing to restart when refreshed.
- TASK 78 DONE (spec posted on #1233, reported): DESIGN SPEC comment on #1233 (Calm rows) + section listing every difference from the owner's 06:20 before-screenshot (private). Opus sub-agent writes the draft in the session scratchpad (design-spec-1233.md); I check privacy, then post, report to orchestrator.
- TASK 78 later step (done by TASK 80): after the build is installed, new screenshot, compare side by side with the design, report differences to the orchestrator BEFORE the owner is asked to confirm.
- TASK 79 DONE, reported to inspector (nothing filed): monthly credits investigation, read-only; report C:\work\Oren_study
eports\executor-79.md; report to inspector in short plain words (one line to orchestrator).
- TASK 80 DONE 06:52: #1348 board installed (normal install restored after temporary test views); 5 breakages + differences posted on #1233; reported to orchestrator (watchdog restart is its call). Not confirmed by owner; #1233 open. A re-check follows only on a new orchestrator task.
- TASK 81 DONE 07:16: after #1351 all 5 board faults fixed on the PC; remaining look differences on #1233; no watchdog restart; reported to orchestrator. #1233 open for the owner confirm.

## After 08:00 (30 Nov)
- NEW TASK 80 (inspector numbering) DONE: repo move check #796/#797/#813, report C:/work/Oren_study/reports/executor-80.md: NO-GO today; fixes 1 Dec, switch 3 Dec, rename 6-7 Dec. Reported to inspector + orchestrator.
- TASK 82 DONE: board check after #1361: 5 pass; running tasks wrong, links partly; comment on #1233; reported to orchestrator.
- Move plan (owner asked in my chat to be proactive): orchestrator owns it. #796 already manual; inbox files pre-flight issues (held manual until the OWNER'S YES), fixes #796 owner steps, gets #787/#790 plans. Orchestrator will send the numbers. OWNER SAID YES to the fix work (chat, 30 Nov ~09:10; passed to orchestrator; not the privacy lists, import, switch, rename). PC steps (first import, switch) are mine when dispatched. I asked the owner in chat 'start the fix work?' (recommended yes): ANSWERED YES, done.
- 09:08 orchestrator usage alarm: my sub-agents 13.1% of day (limit 10%). Both finished, none running or looping.

- TASK 83 DONE 09:18: both board points pass; comment on #1233 (open for the owner's look).
- 09:12 owner asked in my chat: pass faults to orchestrator + fix all: inbox filed #1383-#1389. Owner asked for refresh-by-overlap task: filed #1382 (P3). Tell the owner these.

## Done 30 Nov
- TASK 76 (inspector coverage check) DELIVERED to inspector: reports/executor-76.md.
- TASK 73 done (06:01, #1300 closed). Inspector TASK 74 usage epic: #1332 with steps #1333 etc. TASK 68, 69, 70, 71, 72, ORC-3 done (reports executor-68..72.md).
- Filed on owner yes: #1331. Nothing else from reports 69/70 may be filed without a new yes.

## Open (not mine unless tasked)
- recover.py refresh can time out if the role saved just before without rewriting its state file.
- Open points from TASK 76 awaiting owner/orchestrator: run #1329 now? (a run-1329 window was open at 06:09) move #1337 up? stale owner question 1740ec3897cf (PR #1283 merged; asked orchestrator to drop it).
- Screenshots (terminal text; never upload) left in an old session scratchpad; deleting was denied.
- TASK 64: setting console secrets was DENIED by the permission check; do not retry without the owner's direct permission. TASK 72: listing Claude process command lines was DENIED; not worked around.
