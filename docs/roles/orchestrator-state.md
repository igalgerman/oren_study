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
- PARALLEL (owner yes ~09:3x): build by hand in parallel, merge ONE at a time (own review + sync/switch each): A #1260 then #1261; B #1262; C #1268 then #1269; D #1264. Started #1260 #1262 #1268 #1264 (label manual; #1262 blocker line removed). #1265 in fix. Start #1261 after #1260 merges, #1269 after #1268.
- PRs: #1260=1273, #1262=1271, #1264=1270, #1268=1272, #1265=1267; reviewers started by hand. Merge one at a time. FREEZE LEAK: watchdog review-gap ignores the freeze, so the PRs are set DRAFT; right before merge: gh pr ready <pr>, then merge.py.
- 09:37: #1267 (#1265) MERGED. #1273 (#1260) armed auto-merge, then sync + start #1261. #1272 (#1268) T1 tester test-1268 running. #1271 (#1262), #1270 (#1264) in fix, then re-review.
- 09:40: #1273 (#1260) MERGED+synced (3c0aa18). #1261 worker running. #1262 (PR 1271) and #1264 (PR 1270) re-review. #1268 (PR 1272) T1 test running. Canary #330 alarms are expected while frozen.
- #1268 (PR 1272) MERGED+synced 1ce2df8; #1269 worker started. Check after ~09:55 that the watchdog started nothing while frozen.
- #1262 (1271) merged; #1264 (1270) auto-merge armed, NOT merged yet (sync after it merges). Left: #1261 PR 1276 in review, #1269 worker. Then 3 h frozen measurement, then wait for resume.
- #1269 (1277) merged+synced. Left: #1261 (1276) in fix then re-review; #1264 (1270) in fix (test_recover). Then 3 h frozen measurement.
- NEWEST order (owner yes to reports/executor-56.md; replaces earlier order): by hand one at a time: #1265, #1260, #1261, #1262 (incl. refresh while frozen), #1268, #1269, #1264; then 3 h frozen measurement; then wait for the owner "resume". AFTER resume: #1263, #1227. Per issue: label manual, worker (remote.start + remote_worker_prompt, model per label), reviewer (opus), tester only if T1+, merge.py, sync (config.toml override), one line to inspector.
- LATEST owner order (~09:0x): freeze stays until he says resume (no unfreeze after #1265). By hand, one at a time: #1259, #1265, #1227 (owner-merge), #1260-#1263. Executor TASK 56 planner may add/reorder: wait for the owner yes on that after #1265. Reviewed+tested green PRs may be merged. Start nothing else.
- #1259 DONE (PR #1266 merged, synced; real-run check of the start limit after resume: .runs/<n>/model_starts.json; review notes: hold check order + park in generic except). #1265 worker started by hand (label manual); then reviewer (remote.start + remote_review_prompt), tester only if T1+, merge.py, inspector line. Then #1227 (owner-merge), #1260-#1263.
- OWNER yes (via inspector ~08:43): AFTER the zero-lane number is in (inspector tells me; no automatic trigger), run #1259 by hand (one cloud worker via remote.start, one reviewer, tester only if needed, merge.py on PASS), then #1265 the same way. Freeze stays on for everything else.
- PC observer fallback OFF: uncommitted ai_observer_minutes = 0 in config.toml; UNDO at unfreeze: git checkout tools/runner/config.toml (check the diff first) and touch tools/runner/runner.py. The dirty file may block the main-checkout sync.
- config.toml observer-off = local skip-worktree override. Sync after EACH merge: git update-index --no-skip-worktree F; git checkout HEAD -- F; git pull --ff-only; sed ai_observer_minutes back to 0; skip-worktree; touch runner.py (never stash pop: it left conflict markers once). UNDO at resume: no-skip-worktree + checkout + touch. Executor plan: reports/executor-56.md.
- Frozen since 08:27 (week 17%). Undo ONLY on the owner's word: python tools/runner/runner.py --unfreeze. Start nothing (no cloud review/fix/test by hand). Merging reviewed+tested PRs stays on. Keep turns minimal.
- In flight at freeze: #653 (slipped in 08:27:19), #1237, #1256.
- #791/#1157 DONE: merged 09:24 (6fcd5f0), closed. To do after deploy verified: LIVE line on #791 (no real name in GitHub text); live tour result. #815 stays frozen (was blocked on #791). LIVE line posted, deploy healthy.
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
