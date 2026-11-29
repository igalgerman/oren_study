# Executor state (handoff, 29 Nov 2026 15:23 Israel)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: the executor makes no PRs, branches or pushes; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come straight from the inspector. Report to the sender + one line to the orchestrator.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: send by name (orchestrator, inspector, inbox) + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md.
- Owner replies: include the plan table, issue numbers explained in plain words.

## Latest (29 Nov)
- TASK 60 done (reports/executor-60.md), TASK 61 done (orchestrator refreshed 15:21).
- 15:23 owner said yes in the executor chat: ran runner.py --lanes-mode 1 --for 3h (until 18:23), then --unfreeze. Tests green on e7b1d1a, no open P0, week 19%. Told orchestrator + inspector.
- Running: background check of the first lane starts (tools/runner/.runs/runner.log, governor.json). If this session restarts, just read those files once.

## Open (not mine unless tasked)
- After 18:23 the override ends and the governor picks the lane count again.
- #744: stale owner_q.json pending entry (orchestrator or owner removes it, copy the file first).
- #1233 install + screenshot task comes from the orchestrator after the fix merges.

## Handover
- Owner continues with the inspector (reports/executor-handover-to-inspector.md). 15:37 and 18:07 check results go to inspector + orchestrator, not the owner. If this session restarted, redo the pending check from that file.
- 15:37 check done: starts ok (#653, #1247 merged, #653 again), week 19%, sent to inspector + orchestrator. Only the 18:07 check is left.
- Inspector: send the 18:07 result to the orchestrator promptly; per inspector the owner approved 1 lane to 08:00 only if clean, to be applied before 18:23 (orchestrator applies).
- 18:07 check done: not clean (orchestrator 180k), rest clean; sent to orchestrator + inspector; waiting for a TASK to refresh orchestrator. Override ends 18:23.
- 18:08 TASK 61 (2nd): orchestrator refreshed rc 0; 18:12 override extended: 1 lane until 30/11 08:00 (verified in override.json). All timed checks done; nothing pending.
- TASK 62 done 19:3x: reports/executor-62.md, sent to inspector + FYI orchestrator. Nothing running.
- TASK 63: #1300 not passed (console 403 at 20:09), left open; sent to inspector. Re-run after the owner re-sets the Pages keys and redeploys. Nothing running.
- TASK 64: denied by the permission check (writing Pages secrets); nothing changed; told inspector. Do not retry without the owner's direct permission.
- TASK 65: still 403 at 20:16, #1300 open. TASK 66: board installed, not visible. Both told to inspector. Nothing running.
