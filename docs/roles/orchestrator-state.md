# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-01 19:16 (read this first)
- Cron (session-only, RE-CREATE if lost): e8162c6f, one-shot 2 Dec 00:13: #1332 step 5, 24 h check of #1335 (Due line in its body) -> close, unblock #1322.
- INSPECTOR now asks the owner the remaining merge OKs one by one (1544 next, then 1543, 1551, 1552): do NOT ask them here. Merge only with tools/runner/merge.py after owner_q.py gate says OPEN. 1552 head changed (55d81e1f): check its review/card.
- PR 1536 merged (owner OK on record); #1372 closed; review notes = #1576; #796 now Blocked by #1576.
- Still for the owner after the merges: (a) runs  ! /c/Users/97254/miniforge3/python.exe tools/runner/.runs/credit_compare.py  (agents denied; do not retry; both SAME -> switch [credit_review] on; credit expiry date unverified, key in ~/.oren never print, amounts never on GitHub); (b) GitHub edit history of #1558/#1559/#1564 still holds the child name (gap filed #1568).
- #1563 (trio) merged ~18:00; deploy/LIVE not checked. #1562 waits for the T2 tester (1 lane only). #1558 starts reset once; no second reset without a new reason.
- Usage: OVERUSE alarm (week 46%, projected 102%): one-line replies to routine notices, no extra checks.
- Known false alarm: WATCHDOG 'PRs wait for review' / idle escalation for owner-merge PRs (#542).
- Not verified: #1483 weekly usage review runs 3 Dec 09:00 (no check exists).
- No PushNotification tool. Owner asked for a plan table in replies; he opens /lanes himself.

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- no-automerge / owner-merge: do not remove labels. Do not edit owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. NEVER change or probe the safety stop; lanes limited by the governor are intended.
- Never label batch members blocked. Send the inspector a summary after owner decisions.
- Owner (30 Nov): usage savings first; limit only SELF-STARTED work; owner-applied changes come as a ready script.
- Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Older history: orchestrator-state.full-20261201-0712.bak, orchestrator-state.full-20261201-1925.bak
