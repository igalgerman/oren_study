# orchestrator state (rolling handoff, #923)

## Now (2026-11-29 07:33)
- Weekly usage tight: keep turns tiny.
- #1055 merged + live (LIVE line on #873), follow-up #1238.
- #1157 (#791): owner gave an ADVANCE yes for its NEW head, only if review + T3 pass on it. Head still dffa65f, conflicting, T3 running (runner usually merges main itself, #840). When the new merge-ok question is up AND both hold: hc send inspector (t40h) the key; inspector records with chat-answer (Telegram confirm may be needed). Then merge, tell inspector, remove 'blocked' from #815 (draft PR #1235).
- Monitors (die with the session): b7nnq22hj TEST lines (~07:48), bvj9hzrhs #1157 head/new question (~08:02).
- #1232 (#1204): cloud fix started 07:28 (session_01USAbYNmXxW3ktCHMgUj3UC).
- #1240 running; #1246-#1248 blocked by it (one change at a time).
- #1215 merged (#1234): its real-run check (control sub-agents on Sonnet) not done yet.
- #1233 has a worker again; after its PR merges send executor the install + on-screen check.

## Open threads
- Usage changes ship ONE at a time with real-run check: #955 -> #1213 -> #1215 (PR #1234) -> #1216 -> #1218 -> #1219 -> #1220. #1227 later (owner-merge), #1228 after cuts.
- Health build #1222-#1226: no ready label until usage cuts merge. #1082/#1084 blocked by #1223.
- Owner step (inspector has it): learn-quest auto-merge only after first push + protection rule (#796).
- NOT FILED (permission denied, owner to decide): queued owner questions never post (10 s quick budget in owner_q.post).
- Batch check 07:18: no area had 3+ related unblocked P2/P3; none made.

## Decisions
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- merge.py may only arm auto-merge: confirm merged=true.
- no-automerge / owner-merge: merge.py checks the owner merge-OK; do not remove labels.
- Do not edit .runs/owner_q.json or governor state by hand or through module internals.
- Start work with a plain pass only; runner.py <n> starts a LOCAL worker.
- A run saying DONE is not proof the issue closed: check.
