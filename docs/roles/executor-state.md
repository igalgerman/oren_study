# Executor state (handoff, 28 Nov 2026 ~22:45 Israel)

## Rules in force
- Role file: C:\work\Oren_study\EXECUTOR.md. ONE PR PATH: the executor makes no PRs, branches or pushes; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come straight from the inspector (owner 21:05). Report to the sender + one line to the orchestrator.
- Models (owner, 28 Nov): Sonnet is the default for tasks; Haiku only for very simple status/log summaries; Opus only when a task names it; reviewers stay Opus medium+. No Fable; high effort only when asked. Week burn ~1.26%/h vs 0.54%/h sustainable (#1116).
- hc addresses move: send by name (orchestrator, inspector, inbox).
- Queue log: C:\work\Oren_study\executor_queue.md (all tasks today, status + links).

## Running now
- Nothing of the executor's. One older board sub-agent may answer late; its work is done.

## Open threads (waiting on others)
- #744: stale entry in owner_q.json 'pending' (a failed post, not a question). Edit was denied by the permission check; the orchestrator or owner removes it (copy the file first).
- #1116 (P1): burn_fit falls back to priors; no week projection; OVERUSE right in outcome, wrong reason.
- #1119 / #1120 / #1121: board mod, data files, answer buttons (orchestrator owns).
- #1059: no log-download runs until #1059 merges (it can overwrite local copies).
- #981 / PR #985: tools/file.py can crash after creating an issue: check by URL before any retry.
- After #923 merges: one-time inspector-state rewrite (done by someone with the role files).
- FLOW.md still says max_core (5) and governor_ceiling 16: follow-up issue to file once #939/#952 are both merged (check).

## Done today (see the queue file for links)
- Branch prune 412 deleted, backup reports/branch-backup-2026-11-28.tsv; delete_branch_on_merge on.
- Watchdog restarted alone twice (for #942 and #945), exactly one live; inbox restart real-run test PASS.
- Health check, PC resource table, #240 checkpoint, #1051 skill audit, herdr research, board options v1-v3 (private artifact, never share), work map v4 (private artifact).

## Update 2026-11-28 22:43
- Restarted from handoff. Filed #1129 (P3 docs: stale max_core number); closes the FLOW.md follow-up thread above.

## Update 2026-11-29 06:01
- Inspector TASK 46 (usage breakdown) done: reports/executor-46-usage-breakdown.md (parent folder); sent to inspector, FYI orchestrator. Attribution fix belongs to #955. Nothing running.

## Update 2026-11-29 06:10
- Inspector TASKs 47, 48, 49 done: reports/executor-47a/47b/47c, executor-48, executor-49 (parent folder reports/); sent to inspector, FYI orchestrator. Nothing running.
- For later: run executor sub-agents on Sonnet unless a task names another mode (47a). Health build steps (#1068, #1069 lists) have no issues: inspector/orchestrator decide.

## Update 2026-11-29 06:23
- TASK 50 done: facts comment on #1233; sent to orchestrator. Next from orchestrator after the fix merges: install + on-screen check (never commit the screenshot). Nothing running.

## Update 2026-11-29 07:21
- Inspector TASK 50 (rate limit) done: reports/executor-50.md; sent to inspector, FYI orchestrator. Next fix (cached rate-limit error) has no issue yet: inspector files. Nothing running.

## Update 2026-11-29 08:36
- Inspector TASKs 51-55 done: reports/executor-51, 52, 52a, 53-first, 53, 54 (comment on #1259), 55 (parent folder reports/).
- Open: zero-lane watch (background job of this session, from 08:27; result reports/executor-53-zero-lanes.txt, notes -notes.txt). When it ends: send inspector the %/h and fill the pending line in executor-55. It dies if this session restarts: restart it from reports/ notes if no result file.
- #791 needs the manual label before unfreeze (asked orchestrator, not confirmed).
- Keep executor usage low: sub-agents on Sonnet unless a task names another mode.

## Rules (update 2026-11-29 08:39)
- Owner yes (29 Nov): executor helper sub-agents run on Sonnet unless the OWNER names Opus; reviewers unchanged; never Fable. Role file change = #1264.

## Update 2026-11-29 08:42
- When the zero-lane watch ends OR gives up: send the result to the inspector AND to the orchestrator with the words: zero-lane number in: start #1259 by hand now (owner yes). (inspector instruction)

## Update 2026-11-29 08:43
- Zero-lane watch replaced (old one needed usage_hist, which stops when passes stop). New: reports/executor-53-zero-lanes.py (reads usage.json every 5 min, 3 h, ends early if a lane starts). Restart it if this session restarts; samples in -samples.txt.

## Update 2026-11-29 09:05
- Zero-lane wait DROPPED by the owner: watch stopped, samples kept. Do NOT restart it and do NOT send the start-#1259 line (this replaces the earlier notes about it). Nothing running.

## Update 2026-11-29 09:15
- Inspector TASK 56 done: reports/executor-56.md. Flagged to orchestrator: uncommitted config.toml line blocks fast-forward. Nothing running. Context is large: fine to refresh this session.

## TASK 57 running (inspector, 29 Nov ~10:22 IL)
- Background script C:/work/Oren_study/reports/executor-57-frozen.py (3 h, week 18 at start). If this session restarts, it dies: re-run it with run_in_background (it continues from executor-57-frozen-samples.txt).
- At the end: send the inspector %/h from reports/executor-57-frozen.txt; rule: >= 0.45 means do not resume. Mark row 57i done.
- 11:03: TASK 57 watch STOPPED by Claude Code (PC low on memory). Do not restart unless asked. Samples 10:21-11:01 all week 18. usage_hist.jsonl still gets a sample every ~10 min (#1269), so the 3 h figure can be computed from it at/after 13:22 when asked.
- 11:0x: inspector t40h shows finished; told orchestrator instead.
- 11:25: TASK 58 (inspector t43v): watch restarted (background id bt6t83szo), new sample 11:25:21, ends ~13:25 IL. Then send inspector %/h from reports/executor-57-frozen.txt (>= 0.45 = do not resume); if killed again, compute from usage_hist.jsonl.
- ~12:00: watch killed again (low memory), last sample 11:55:22 week 18. NOT restarted. When asked after 13:25: compute from usage_hist.jsonl (week 18 at 10:21:45), write reports/executor-57-frozen.txt, >= 0.45 %/h = do not resume.
- 13:3x: TASK 57 done (18->18) and TASK 59 done (reports/executor-59.md: NOT READY, auto-refresh bug handoff.py:304, not filed). Nothing running.

## HANDOFF 29 Nov (before refresh)
- Nothing running, no background tasks. Last done: TASKs 57, 58, 59 (reports/executor-57-frozen.txt, executor-59.md; 59 answer sent to the inspector).
- Open (not mine unless tasked): auto-refresh bug handoff.py:304 not filed; #1233 install + screenshot task comes from the orchestrator after the fix merges.
- Sub-agents on Sonnet unless the owner names Opus. Wait for the next TASK; start nothing on own.

## Update 2026-11-29 15:21
- Restarted from handoff. Inspector TASK 60 done (haiku): reports/executor-60.md = NOT READY; sent to inspector, FYI orchestrator. Nothing running. Owner replies: include the plan table (memory plan-table-in-every-reply).
