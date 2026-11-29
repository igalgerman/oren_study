# orchestrator state (rolling handoff, #923)

## Now (2026-11-29 07:20, restarted fresh at 07:11)
- Weekly usage tight, 2 normal lanes + express: keep turns tiny.
- Owner said merge both #1055 and #1157 (via inspector ~07:15). Neither merges without TEST: PASS on the head.
- #1055 (#873) head a23c6cc: review PASS-NOTES T1. New cloud tester started ~07:18 (session_01USAbYNdsL6pm3SzurUGL4j). On TEST: PASS: merge.py 1055, confirm merged, tell inspector. Runner will not do it (auto-resumes used up). Follow-up #1238.
- #1157 (#791) head dffa65f: review PASS, T3 tester run by the runner. merge-ok question key b15ce2fe5ad9 sent to inspector (they record with chat-answer). Runner merges after TEST PASS + record; if it does not, merge.py 1157. Then tell inspector; remove 'blocked' from #815 (draft PR #1235).
- Monitor b7nnq22hj watches both TEST lines until ~07:48; it dies with the session.
- Inspector gave executor TASK 50 (GitHub rate limit after #1103).

## Open threads
- Usage changes ship ONE at a time with real-run check: #955 -> #1213 -> #1215 (PR #1234) -> #1216 -> #1218 -> #1219 -> #1220. #1227 later (owner-merge), #1228 after cuts.
- #1232 (#1204): shard 3 failed after main merge; runner lane has it.
- #1233 factory board: STUCK needs the PC; after the PR merges send executor the install + on-screen check (no screenshot in the public repo).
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
