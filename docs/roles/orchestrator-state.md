# orchestrator state (rolling handoff, #923)

## HANDOFF 2 Dec 22:00 (read this first; restart fresh)
- Due: 2026-12-03 09:00 send t584 "push" for PR 2 (private 1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md). Due: 2026-12-03 18:00 ask t584 for status. Owner sitting Thu 3 Dec 19:00-22:00.
- GitHub Actions had an outage (~17:10-21:30 UTC+2 ish); branches pushed then got no CI: fix = `gh pr update-branch N` (main-only merge keeps the review), then `merge.py N` arms auto-merge. Never gh pr merge.
- Main-red fix 1746 merged. Merged today: 1746, 1761 (1744 credit allow list), 1764, 1754 and earlier list.
- Open PRs: 1747 (1722) and 1740 (1734): auto-merge armed, wait for tests. 1739 (1728), 1763 (1760 refresh fix), 1762 (1752 console merge-OK buttons; cloud re-review for head 50893a0 running, T2 needs tester PASS), batch PRs 1704, 1705, 1713 (branches updated with main 21:5x, CI re-running, auto-merge armed), 1690 (green, PASS T0; owner yes was for an OLD head; no card for head c70b99a: issue 1769 express running (run-1769) posts cards per head; after it merges the owner answers once).
- Credit lane: 1744 and 1766 merged (1766 at 22:00); executor told 22:00 to rerun the retest (cap 6 USD, ~2.9 spent), then switch-on card to the owner. Executor already told.
- Queue order by hand (Blocked by lines in comments): 1752 -> 1753 -> 1755 -> 1756 -> 1757 -> 1758 (refresh warning at 100k for orchestrator, inspector, executor) -> 1759. 1760 (refresh accepts a fresh handoff) PR 1763. Stuck-issue labels given today: 1715, 1724, 1726, 1730, 1731, 1732 ready-for-agent. Chains: #1340 -> #1342, #1285 (blocked on 1339/1340), keep.
- Unblocking a CI-timeout block: remove blocked + needs-orchestrator and comment; the runner may restart a pass on it: watch for duplicate workers on issues that already have a PR.
- Owner decision 2 Dec: usage alarm accepted, no cuts until Sat 5 Dec 17:00. Cloud-watch: option 1, owner step CLOUD_WATCH=true is on his to-do list (issue 1689 closed).
- Mistake today: `recover.py --help` runs the real recover (it removed finished terminals only). Never call recover.py except `refresh <role>` / documented flags. The inspector was restarted with `recover.py refresh inspector` (works only when the role writes a NEW handoff).
- Permission classifier denied: a process listing, and posting a merge-OK card by hand (runner.merge_ok_post_if_green). Not worked around.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.
