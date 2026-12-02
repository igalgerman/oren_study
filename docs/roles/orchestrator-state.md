# orchestrator state (rolling handoff, #923)

## HANDOFF 2 Dec 23:05 (read this first; restart fresh)
- Due: 2026-12-03 09:00 send t584 "push" for PR 2 (private 1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md). Due: 2026-12-03 18:00 ask t584 for status. Owner sitting Thu 3 Dec 19:00-22:00.
- NOW 23:20: issue 1782 (express, ONE PR: factory board shows credit spent/left, Freeze, cleanup of duplicates, whole-board UX review; run-1782 in the cloud, reviewer checks the owner additions, a miss = fix round). PR 1778 (1777) merged. Open PRs: 1763, 1762, 1771, 1690 (parked). 1605/PR 1690: owner 23:17 NO reset now; Due: 2026-12-03 18:30 decide the one reset with the inspector so fix+review+merge-OK card fall in the 19:00-22:00 sitting (FIX verdict: flow-runner.md tester wording must be 'own D1 + KV, never the live save or log (#1682)'). 1784 = code fix for the merge-forward churn. Owner script board-reload.py (to-do x-y-herdr-aadb980b) not yet run.
- Queue (Blocked by lines): 1782 -> 1773 (credit lane alarm: two unread in a row) -> 1753 -> 1755 -> 1756 -> 1757 -> 1758 (refresh warning ~100k orch/inspector/executor) -> 1759. 1776 folded into 1777. 1715, 1724, 1726, 1730, 1731 ready. 1732 (PC load) is manual: executor says RAM steady 82-93 percent, fix = refresh executor and orchestrator, then playwright MCP off for control sessions if still >90.
- Credit lane: ON since owner 22:23 (script ran). Executor: look at first live ledger lines (tools/runner/.runs/credit_review_ledger.jsonl, no compare flag); two unread in a row = set OFF (undo copy config.toml.bak-1669-20261202-222321). No automatic alarm until 1773 merges.
- Factory view: owner cannot see PR 1775 board yet. Cause: installed mod (30 Nov) AND main checkout both old (checkout 3 behind, config.toml dirty from owner switch-on, origin also changed it). Executor has TASK board-reload (one owner script: update checkout keeping his credit_review keys, run install.sh, no herdr restart). Wait for its report; do not run install.sh by hand.
- 1731: owner decided keep cap 400 (question answered, noted on issue). Dry run: 34161 of 250000 chars; full coverage about 14 Dec.
- Gotchas learned: after an Actions outage use `gh pr update-branch N` then `merge.py N`. Unblocking a CI-timeout issue may restart a pass: check for a PR first. Reopened issue 1772 stayed unreadable to the runner (stale closed read): file a NEW issue instead (1777). hc send text: no backticks. recover.py: only `refresh <role>`; never --help. Classifier denied a process list and posting a merge-OK card by hand: not worked around.
- Owner decision 2 Dec: usage alarm accepted, no cuts until Sat 5 Dec 17:00. Cloud-watch variable CLOUD_WATCH=true is on his to-do list.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.
