# orchestrator state (rolling handoff, #923)

## Now (2026-11-29, saved on HANDOFF NOW, orchestrator at ~228k)
- Weekly usage tight, 2 normal lanes + express: keep turns tiny. Inspector note only if the owner must act or it answers its request.
- Passes SKIPPED on GitHub rate limit since ~06:26, again 06:56-07:04 (gh GraphQL RATE_LIMIT of the App installation in the cache refresh; owner graphql fine). Watchdog retries with backoff (#1103).
- #1213 reopened express: alarm works, NO real refresh yet. Cause (inspector, handoff.py): refresh_due needs idle + still screen 180 s + owner quiet 20 min + not busy at once; blocking reason not logged; CONTEXT-OVER told only the orchestrator. All in the #1213 body now.
- #873 / PR #1055: head a23c6cc reviewed PASS-NOTES, TEST: T1. Tester test-873 started ~06:35. Background watcher bt1ig3t50 dies with this session: check the PR comments yourself; merge with merge.py 1055 only after TEST: PASS for that head.

## Open threads
- Usage changes ship ONE at a time, real-run check after each, revert on stall/lost handoff/failed restart: #955 (reopened, 'other' 61.8%) -> #1213 -> #1215 (started) -> #1216 -> #1218 -> #1219 -> #1220 (now P1). #1227 monitoring (after #955,#1213, owner-merge). #1228 half game/half infra soft rule (after cuts).
- #791 PR #1157: running; merge only via merge.py after an owner merge-ok question for the exact head (chat 'yes' is not a record). Tell the inspector on merge. #815 same; STUCK part 1 only (draft PR #1235), 'blocked' until #791 merges, then remove it (no automatic trigger).
- Owner merge OK ('yes i want ok') covers #791/#815/#1121 per the inspector; not #796/#797.
- #1233 factory board: requeued; after merge send executor the install + on-screen check (NO screenshot in the public repo).
- Health build #1222-#1226: no ready label until the usage cuts merge. #1082/#1084 blocked by #1223.
- Owner step (inspector has it): learn-quest auto-merge only after first push + protection rule (noted on #796).
- Filed today: #1209, #1221, #1236 (false repo alarm), #1237 (false cloud start failure). #1146 closed. #1033 gate OPEN.
- NOT FILED (permission denied, owner to decide): 'queued owner questions never post: 10 s quick budget in owner_q.post'.

## Decisions
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- A stored .runs/<n>/resume can be stale: check the head against its review before letting it resume.
- merge.py may only arm auto-merge: confirm merged=true.
- no-automerge / owner-merge: merge.py checks the owner merge-OK; do not remove labels.
- Do not edit .runs/owner_q.json or governor state, by hand or through module internals.
- Start work with a plain pass only; `runner.py <n>` starts a LOCAL worker on the PC.
- A run saying DONE is not proof the issue closed: check.
