# orchestrator state (rolling handoff, #923)

## HANDOFF 3 Dec ~16:15 (read this first; restart fresh)
- Due lines (all on issues, the watchdog reads them): 1614 16:40 (PR 1810 new head d1a323e7 = merge of main only; cloud review started 16:10; CI was red on shard 2 arcade-desktop = flake, t584 reran, flake issue 1836 filed; owner merge-OK was for old head bda4d93d: if merge.py refuses, ask inspector to relay ONE more card, content same; then merge.py 1810, check deploy 7 of 7 parts + live tour, owner script keeps family switch OFF, undo notes: D1 read error counts as enforced). 846 16:30 (PR 1822 shard balance, cloud fix started 14:57; re-review then merge.py 1822). 1605 18:30 decide the ONE reset of 1605 (PR 1690 parked, conflicts with main; FIX: flow-runner.md tester wording own D1 + KV, never the live save or log 1682). 1340 on 4 Dec after 15:50: swap blocked for ready-for-agent (1339 merged as PR 1830 3 Dec 15:50; 1285 and 1342 follow). 1716 on 5 Dec (body Due line). 1731 on 14 Dec. 1818 closed: fix live (translate=no in live HTML); STILL TO DO: read the deploy tour LIVE line and send the owner ONE line (also: on his PC turn off always-translate Hebrew if still English).
- Open PRs: 1810 (above), 1821 (cloud-watch on + private repo guard, issue 1741; auto-merge armed, owner OK given; after merge: one workflow_dispatch run noted on 860), 1822 (846), 1690 (parked). Merged today: 1806, 1797, 1815, 1817, 1805 (owner yes on name history, branch gone), 1819 (1818), 1830 (1339).
- Running: 1831 Slack bridge (P1, owner FIRST priority, Opus, window run-1831, ETA ~17:17; Roy never woken by bot, inspector only poster, noise limit + pinned open-questions view in Acceptance; after merge inspector checks live connect). 1765, 1825 (usage follow-up, was blocked by 1797 which merged, should start), 1824 (name guard P1), 1816 (merge-OK card spam P1), 1820 (interaction check skips private repo), 1826 and 1827 (retro answers, 6 leftovers), 1836 (flake). 1828 dots issue PAUSED (later), owner said stop.
- Rules I set: no hand starts while the usage brake holds (governor lanes 2, owner: no cuts until Sat 5 Dec 17:00); exceptions only owner/inspector orders (1818, 1831). Do not run runner.py --help (it starts a pass). Runner takes ISSUE numbers; cloud review/fix: runner.cloud_job(n,'review') from tools/runner; tester via remote.start with tester.prompt. hc send to run-N windows is not delivered (comment on the issue instead).
- Not done: main checkout dirty config.toml (owner credit keys, owner applies); interaction limit of learn-quest gone (owner command in the alarm, he must run it); GitHub app core rate limit showed 4999/5000 (watch).
- Gotchas: gh pr update-branch N then merge.py N after an outage; merge-OK is per head (#904); hc send: no backticks, single quotes; a classifier denies process lists and hand-posted cards.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.

## UPDATE 3 Dec 16:27 (newer than the lines above where they differ)
- PR 1810 MERGED 16:22 (head d1a323e7, PASS-NOTES, owner OK). Due 16:55 on 1614: deploy 7 of 7 parts + live tour; family switch stays OFF until the owner runs his ready script; PR 3 of 1614 (t584 waits) only on my word after that.
- PR 1831 Slack bridge MERGED (PR 1835, 16:19); inspector checks live connect. 1831 closed.
- Filed since: 1836 (arcade-desktop flake), 1837 (P1: PC runner stale, main checkout 15 behind because config.toml owner overrides; move to config.local.toml via owner script), 1826, 1827, 1824, 1825, 1816, 1820. 1828 paused (later).
- PR 1821 auto-merge armed (owner OK). PR 1822 (846): cloud fix started 14:57, Due 16:30 on 846: re-review then merge.py 1822.
- Still owed: ONE line to the owner that 1818 fix is live (translate=no in live HTML; read the deploy tour LIVE line first).
