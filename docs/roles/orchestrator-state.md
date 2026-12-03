# orchestrator state (rolling handoff, #923)

## HANDOFF 3 Dec ~21:50 (fresh start reads this)
- Queue (owner orders first): 1837 safe sync (P0, worker started 21:4x; PR 1859 open), 1868 credit pace per MONTHLY cycle (29th; PR 1869 open) then 1870 credit extra jobs (Opus), 1871 watchdog hang P0 (4 restarts in 45 min; step time limits; not started yet), 1855 trust path (PR 1866 in cloud fix round; DONE only with 1867 wiring P0 + owner script 1855_relay_rules.py by executor; do NOT close 1855 at 1866 merge), 1860 fast path P0, 1857 Slack org + oren-tasks + oren-dot P0, 1858 allow scripts P1, 1863 disk alarm + worktree cleanup P1, 1226, 1808, 1809, 1812, 1823, 1848 (flake, P2).
- OPEN PRs: 1866 (Due 4 Dec 10:00 on 1855), 1859, 1869, 1849 (conflicts, cloud resolve), 1690 (1605 relabeled ready-for-agent, worker should start), 1854.
- 3-REPO MOVE (owner deadline Sat 5 Dec evening): re-plan posted on 796; Due lines in its body: Fri 4 Dec 08:00 proof verdict + owner sitting 2 (09:00, ~15 min, cutover), Sat 5 Dec 12:00 progress; sitting 3 Sat 10:00 (~20 min merge OKs 1636/797 + freeze 1637). Proof-run result NOT read: no tool; ask inspector/executor to read mirror/preview/canary. Move work goes ahead of Slack follow-ups except 1871.
- Still owed: ONE line to owner that the 1818 translate fix is live (read deploy tour LIVE). After deploy: LIVE line then close 1726 (PR 1838 merged), 1224 (PR 1847 merged). 1701 (PR 1840 merged), 1861 (PR 1862 merged).
- Other Due lines: 1340 4 Dec after 15:50 (swap blocked for ready), 1732 5 Dec 09:00, 1716 5 Dec, 1757 7 Dec 10:00, 1731 14 Dec, 796 above.
- Runner false STUCK after merged PRs: 1841 (4 cases: 1429, 1159, 982, 1861); close the issue and strip blocked labels by hand.
- No PushNotification tool in this session (beatcheck push asks could not be sent). Disk C: was full (0.7 GB), 8 GB free at 21:35; executor cleanup script pending.
- Rules: usage brake until Sat 5 Dec 17:00: no hand starts except owner/inspector orders. python = C:/Users/97254/miniforge3/python.exe. cloud_job(n,'review'|'fix', text) from tools/runner runner. Refresh a role: recover.py refresh <role>. Never name the dot or the owner in GitHub text. Owner scripts only for CLAUDE.md/permissions. merge.py only.
## Decisions (standing)
- Never hand-merge a head newer than its review; no-automerge/owner-merge stay. Never edit owner_q.json or governor state. A permission denial is never worked around.
