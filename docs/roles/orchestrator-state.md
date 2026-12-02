# orchestrator state (rolling handoff, #923)

## HANDOFF 2 Dec 23:05 (read this first; restart fresh)
- Due: 2026-12-03 09:00 send t584 "push" for PR 2 (private 1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md). Due: 2026-12-03 18:00 ask t584 for status. Owner sitting Thu 3 Dec 19:00-22:00.
- Open now (check `python tools/runner/startup.py state`): PR 1778 (issue 1777: factory board balance from ~/.oren/credit_budget.json + #1776 fix; cloud review started 22:4x, T? then merge.py), PR 1763 (#1760 refresh fix), PR 1762 (#1752 console merge-OK buttons, T2 needs tester PASS), PR 1771 (chess part 2), PR 1690 (owner-merge, green; NO merge-OK card for its head yet: the sweep from 1769 is in watchdog.py, the new watchdog t5w6 (restarted 22:16) should post it; if still no card on 1690 check owner_q open, else file P1).
- Queue (Blocked by lines): 1777 -> 1773 (credit lane alarm: two unread in a row) -> 1753 -> 1755 -> 1756 -> 1757 -> 1758 (refresh warning ~100k orch/inspector/executor) -> 1759. 1776 folded into 1777. 1715, 1724, 1726, 1730, 1731 ready. 1732 (PC load) is manual: executor says RAM steady 82-93 percent, fix = refresh executor and orchestrator, then playwright MCP off for control sessions if still >90.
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
