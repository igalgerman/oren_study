# orchestrator state (rolling handoff, #923)

## Now
- 2026-11-28 ~22:40: weekly usage burns about twice the sustainable rate; control sessions and sub-agents drive it. Keep turns tiny, act only on what needs action, no polling.
- One dispatcher for code; inspector may send non-code tasks straight to the executor.

## Open threads
- Executor saved its handoff and was closed for a fresh restart (check one executor is live). Inspector restarting itself.
- #1128 (P1 express): control roles restart with a per-role model; inspector and executor on Sonnet; orchestrator model unchanged until the owner decides.
- Asked of the owner: restart this session; merge nothing else is pending from them except the #1033 design answer.
- #1122 P0 running: core issues cannot start until it merges (then #1072, #791, #815).
- #1055 (#873) held until the owner approves the #1033 design (question sent, --gates 1033).
- #1093 / PR #1101 and PR #1091: awaiting review verdicts; merge with merge.py on PASS of the current head.
- #1116 (usage projection, P1), #1103 split (#1104..#1110), board #1119/#1120/#1121.
- Owner setup #796: not before #791 is merged.

## Decisions
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- merge.py may only arm auto-merge: confirm merged=true.
- no-automerge / owner-merge: merge.py checks the owner merge-OK; do not remove labels.
- Do not edit .runs/owner_q.json (denied by permissions).
