# Executor state (handoff, 2026-11-30 04:25)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers. The owner said they continue in the inspector.
- Usage alarm 29 Nov evening (orchestrator): sub-agents over the daily limit, runner frozen, week over limit. Start no new sub-agent unless a task needs it.

## Nothing running (no sub-agents, no timers)
- Restarted from the handoff after 00:24; no new TASK arrived since.

## Done 29 Nov
- TASK 60-66 done earlier (see queue log).
- TASK 64: setting the console secrets was DENIED by the permission check. Do not retry without the owner's direct permission.
- TASK 67: #1300 NOT passed, left open: console HTTP 403 at 21:11, after both redeploys (20:13, 20:23). Reported.
- ORC-1: inspector refreshed 20:53.
- ORC-2: facts on #1233: board installed, not docked (shipped 'main' layout has no block). Reported.
- Usage alarm answered to the orchestrator.

## Open (not mine unless tasked)
- owner_todo.py list shows empty instead of failing on 403 (side defect, no issue filed).
- recover.py refresh can time out if the role saved just before without rewriting its state file (told orchestrator, no issue filed).
- Screenshots (terminal text; never upload) left in an old session scratchpad; deleting was denied.
