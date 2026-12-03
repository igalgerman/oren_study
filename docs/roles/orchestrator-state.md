# orchestrator state (rolling handoff, #923)

## HANDOFF 3 Dec ~12:10 (read this first; restart fresh)
- Due: 2026-12-03 14:00 if t584 has not pushed anything new for PR 1810, ask it. Due: 2026-12-03 18:00 ask t584 status (PR 1810 = 1614 PR 2, green dc0e0dff, label owner-merge, body now has Refs 1614, cloud review PASS-NOTES TEST T3; a cloud tester T3 started by hand 11:45 (session test-1614, ONE run only, inspector OK). Need: TEST PASS comment for head, then the merge-OK sweep (1769) posts the card for the 19:00-22:00 sitting. Never post the card by hand). Due: 2026-12-03 18:30 decide the ONE reset of 1605 (PR 1690 parked; owner said no reset now; FIX still due: flow-runner.md tester wording 'own D1 + KV, never the live save or log (1682)'). Due: 2026-12-05 09:00 issue 1716 (Edge clip report). Due: 2026-12-14 09:00 issue 1731 (audio coverage).
- Open PRs: 1810 (above), 1806 (chess part 4, issue 1750: fix round done, cloud re-review started 11:28), 1797 (batch 1789: fix rounds done, re-review started 11:28; members 1751 1755 1756 1758 1759 1784 stay unlabelled, covered), 1805 (issue 1727: green, PASS-NOTES, merge HELD until the owner answers the history question: commits 1-3 on public branch lane/1727 held the real name in sw.js, fixed in commit 4; inspector raises it; if owner OKs: merge.py 1805 then delete branch), 1690 (parked). 1803 (1801) and 1791, 1795 merged. 1802 (dashboard tiles + 3rd source: live run-N windows in board.py) is queued behind 1801, started by a pass.
- Rules I set myself: no more hand starts while the usage brake holds (governor lanes 1-2, week 67 percent, owner: no cuts until Sat 5 Dec 17:00); exceptions only express by owner/inspector. Runner takes ISSUE numbers; PR 1810 branch lane/1614-2 is not found by the runner (issue 1811 express filed); I used remote.start / runner.cloud_job with pr_for for the review and tester.
- Filed today: 1787 (done), 1799 (science wording), 1808 (watchdog counts live run-pass window as failed), 1811, 1812 (usage hooks unknown tokens). After chess part 3/4 merge: file the post-deploy pregen.js + voicecheck.js step (1791 merged? check).
- Not done: no PushNotification tool in this session (watchdog stall push never sent). executor-state.md over cap: asked twice, check. Main checkout dirty config.toml (owner credit keys) behind origin: owner ran board-reload 07:15.
- Gotchas: gh pr update-branch N then merge.py N after an outage; runner arg = issue number; hc send: no backticks, single quotes; classifier denies process lists, RAM reads and hand-posted cards: do not work around.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.

## UPDATE 3 Dec 13:25
- PR 1806 merged. PR 1810 head bda4d93d (tour.js parent-live fix 3): cloud review running (started ~13:21); inspector OK for ONE T3 run round 3 after review PASS (no round 4 without asking inspector); card only after TEST: PASS. Due 2026-12-03 15:00 on issue 1614.
- PR 1815 (1757): cloud fix started ~13:21. Issue 1816 filed (owner card spam for PR 1797), P1 ready. 1339 raised to P1 (chain head). 1727 labels freed (PR 1805 held for owner history answer). 1716 body has Due 2026-12-05. 1799 labelled ready.
- Do NOT run runner.py --help (it starts a pass).
