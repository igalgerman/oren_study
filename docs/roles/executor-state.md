# Executor state (handoff, 29 Nov 2026, evening)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers. The owner said they continue in the inspector.

## Nothing running (no sub-agents, no timers)

## Done today
- TASK 60-62 done. Runner resumed 15:23 on the owner's yes; at 18:12 the limit was seen as 1 lane until 30/11 08:00.
- TASK 63 and 65: #1300 NOT passed, left open: console.json ok, console HTTP 403 (last seen 20:16, after the 20:13 deploy). Likely Pages secrets CONSOLE_PUSH_KEY/READ_KEY differ or not in Production (inferred).
- TASK 64: setting those secrets was DENIED by the permission check; nothing changed. Do not retry without the owner's direct permission.
- TASK 66: factory board mod installed (herdr-app check passed, no restarts) but NOT visible on screen (#1233). Try: Ctrl+Shift+P -> Factory board. Rollback: sh tools/herdr/factory-board/install.sh remove.
- All reported to the inspector.

## Open (not mine unless tasked)
- owner_todo.py list shows empty instead of failing on 403 (side defect, no issue filed).
- Screenshots (terminal text; never upload) left in the old session scratchpad; deleting was denied.
