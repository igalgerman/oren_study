# orchestrator state (rolling handoff, #923)

## Now (2026-11-29 07:33)
- Weekly usage tight: keep turns tiny.
- #1055 merged + live (LIVE line on #873), follow-up #1238.
- #1157 (#791): owner ADVANCE yes for its new head, only if review + T3 PASS on it. cbee938: review PASS, T3 FAIL (tour.js:105 selector); cloud fix started 08:15. When head changes: remove labels blocked + needs-orchestrator from #791, plain runner pass (review + T3). When the merge-ok question for the NEW head is up and both pass: send inspector (t40h) its key. Ignore 8ab34f69492c / b15ce2fe5ad9 (old head dffa65f; defect #1252). After merge: tell inspector, unblock #815 (draft PR #1235).
- Monitor bptqdyers: #1157 head change from cbee938 (dies with the session).
- #1232 (#1204): cloud fix started 07:28 (session_01USAbYNmXxW3ktCHMgUj3UC).
- #1240 running; #1246-#1248 blocked by it (one change at a time).
- #1215 merged (#1234): its real-run check (control sub-agents on Sonnet) not done yet.
- #1233 has a worker again; after its PR merges send executor the install + on-screen check.

## 0 lanes (owner order 29 Nov ~08:30, overrides floor 2 and 'start' lines below)
- NEWEST order (owner yes to reports/executor-56.md; replaces earlier order): by hand one at a time: #1265, #1260, #1261, #1262 (incl. refresh while frozen), #1268, #1269, #1264; then 3 h frozen measurement; then wait for the owner "resume". AFTER resume: #1263, #1227. Per issue: label manual, worker (remote.start + remote_worker_prompt, model per label), reviewer (opus), tester only if T1+, merge.py, sync (config.toml override), one line to inspector.
- LATEST owner order (~09:0x): freeze stays until he says resume (no unfreeze after #1265). By hand, one at a time: #1259, #1265, #1227 (owner-merge), #1260-#1263. Executor TASK 56 planner may add/reorder: wait for the owner yes on that after #1265. Reviewed+tested green PRs may be merged. Start nothing else.
- #1259 DONE (PR #1266 merged, synced; real-run check of the start limit after resume: .runs/<n>/model_starts.json; review notes: hold check order + park in generic except). #1265 worker started by hand (label manual); then reviewer (remote.start + remote_review_prompt), tester only if T1+, merge.py, inspector line. Then #1227 (owner-merge), #1260-#1263.
- OWNER yes (via inspector ~08:43): AFTER the zero-lane number is in (inspector tells me; no automatic trigger), run #1259 by hand (one cloud worker via remote.start, one reviewer, tester only if needed, merge.py on PASS), then #1265 the same way. Freeze stays on for everything else.
- PC observer fallback OFF: uncommitted ai_observer_minutes = 0 in config.toml; UNDO at unfreeze: git checkout tools/runner/config.toml (check the diff first) and touch tools/runner/runner.py. The dirty file may block the main-checkout sync.
- config.toml observer-off is a local skip-worktree override (main checkout syncs normally). UNDO at resume: git update-index --no-skip-worktree tools/runner/config.toml && git checkout tools/runner/config.toml && touch tools/runner/runner.py. If an incoming merge changes config.toml the pull aborts: undo, pull, re-apply. Executor plan: reports/executor-56.md (waits for the owner yes after #1265).
- Frozen since 08:27 (week 17%). Undo ONLY on the owner's word: python tools/runner/runner.py --unfreeze. Start nothing (no cloud review/fix/test by hand). Merging reviewed+tested PRs stays on. Keep turns minimal.
- In flight at freeze: #653 (slipped in 08:27:19), #1237, #1256.
- #791 parked (lanes stop + blocked + manual, remove both when it resumes; root cause on #1259, read before unfreeze): needs T3 PASS on 3f0a13f (tester started ~08:15), then merge-ok question, key to inspector. After unfreeze/merge: remove blocked from #791 only if not merged.
- 08:50: 3f0a13f review+T3 PASS, CI green. Merge-ok key 0236b9ed50b0 sent to inspector; after their record: merge.py 1157 (merging stays on under freeze), confirm merged, tell inspector; deploy check; remove manual/blocked from #791 only if not auto-closed. #815 stays frozen.
- Loop found by executor (reports/executor-52.md): #791 relaunch+review, see #1252.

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
