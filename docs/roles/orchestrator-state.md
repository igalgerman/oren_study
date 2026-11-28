# orchestrator state (rolling handoff, #923)

## Now
- One dispatcher (#953 merged): code -> runner issue; non-code -> executor `TASK <id> [mode]`. Executor makes no PRs.
- Guard hook works on the PC (#1046 merged). False positive on read queries: #1058.

## Open threads
- Executor has one private analysis task for the owner; relay its file path when done, then file the neutral bug and logging issues it sends.
- #1059 (P1 express) local file overwrite in a tool; hold further fetches until merged.
- #796 owner setup: do not ask until #791 is merged (a script it needs is missing).
- #935 restart bugs (shell left in a control tab; >2 min). #127 stale code in long processes.
- #1051 skills wiring, #1057 silent cloud worker, #948 status line, #895 owner to-do list: ready.
- #784 parked on purpose (#1028 filed for the repeated notice).

## Decisions
- #904 merged: no-automerge / owner-merge PRs merge via merge.py only with the owner merge-OK for the reviewed head; never remove the label by hand to get around it.
- governor_ceiling 24, max_core 8.
- Never hand-merge a head newer than its review unless later commits are only merges of main; T1+ needs TEST: PASS.
- merge.py may only arm auto-merge: confirm merged=true.
- Cloud start 'no output' from run.cmd usually still creates the session.
- run.cmd <n> by hand can open local workers; prefer unblocking labels, --cloud-review, --cloud-fix.

## Next
1. Relay the analysis path to the owner.
2. Watch STUCK notes (transient gate reads: remove blocked + needs-orchestrator).
