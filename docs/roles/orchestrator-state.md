# orchestrator state (rolling handoff, #923)

## Now
- Dispatcher: inspector and inbox send work to the orchestrator; runner issue or executor TASK. Executor makes no PRs.
- Reviews requested: PR #893 (#892), PR #837 (#830). Merge with tools/runner/merge.py after PASS; confirm merged=true (merge.py may only arm auto-merge).

## Open threads
- PR #926 (#792): conflicts; back with the runner. Biggest backlog chain waits on it.
- PRs #858 merged; #837 #861 #893 branches were updated after #991.
- #911 reopened: App GraphQL budget runs out (gate reads, gh-cache).
- #127 stale code in long-running processes (PR #965). #935 restart must be within 2 min. #974 lane.sh worktrees.
- Executor holds: branch prune after #858 (task sent); #988 filed (governor burn_fit).
- Inbox: #673 ideas filed (#1007-#1024, #407); backlog target ~40 startable, was ~26.
- #784 parked on purpose; its watchdog notice needs no action.

## Decisions
- governor_ceiling stays 24 (owner raised it 28 Nov); max_core 8 (owner, inspector chat).
- Never hand-merge a head newer than its review unless the later commits are only merges of main.
- Cloud start 'no output' from run.cmd usually still creates the session; wait for the window note.
- run.cmd <n> by hand can open LOCAL workers; prefer removing blocked labels, or --cloud-review / --cloud-fix.

## Next
1. Verify #893 / #837 reviews and merge.
2. Check #926 progress.
3. Start a fresh orchestrator session (this one is very long and over its usage share).
