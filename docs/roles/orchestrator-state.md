# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-04 21:53
- Standing: governor decides lanes; python = C:/Users/97254/miniforge3/python.exe; merge.py only; never self-record an owner gate; agents never run owner scripts; never run owner_todo.py seed; kill by pid only; handoff save can hang (timeout 100). Runner arg = ISSUE number. "no open PR" / "cannot read" = GitHub budget guard (stale percent; raw quota is fine): retry 3x sleep 15-30, else rely on the runner pass. Merge-OK card needs review PASS on the EXACT head. Never re-ask the owner for a lost answer (inspector records it). hc target for inspector = "inspector". Watchdog STUCK lines for owner-gate refusals repeat (bug 2105): answer once, no re-work.
- Merged today (21:5x): 2083, 2100, 2063, 2102, 2104, 2099, 2094 (dot read key), 2016 (freeze script PR; never run the freeze script before the Saturday flip), 2109 (2067), 2106 (2098 context cap). Checkout "a" synced after the owner ran the 2067 script.
- OPEN, mine to merge: PR 2092 (2087 dot approval route, PASS-NOTES, owner yes recorded). merge.py refuses: merge_state ignores the answer on the reviewer question. Fix = PR 2115 (issue 2114, lane running): when 2115 is merged and main synced: python tools/runner/merge.py 2092, tell inspector.
- Reviews to do: PR 2113 (2108 nightly retro, cloud review started 21:4x, wait for verdict then merge.py), PR 2111 (1809 feel phone flake): not yet reviewed by me, run --cloud-review 1809 if no verdict.
- Issue 2116 (watchdog tick must run owner_todo.seed so seed entries appear; dot-read-key to-do missing): hand start refused 3x by guard; Due 22:30 on the issue, check a PR exists, else file the guard bug.
- Dot read key: script tools/owner_scripts/2091_dot_read_key.py (--check, --revoke). Deploy of PR 2094 should be live via normal deploy (INFRA DEPLOY_ENABLED=1, executor monitors, TASK 2110 closed by that finding). Proof = owner script --check/verify.
- Issue 2112 (1837 script refuses) covered by 2109, closes when owner ran it (done 21:45): close it if still open. Issue 2107 (executor, 796 edits config.toml) probably covered too: check.
- 2000 (name scrub 14ef11c): waits for owner (GitHub Support request), to-do github-support-4f050a28. 1972 ready-for-human, 1963 Blocked by 1972. 2021 labelled ready-for-agent.
- 796 cutover (executor): 8 h clock ends ~5 Dec 03:13; DEPLOY_ENABLED flip on the GAME repo planned Sat 5 Dec ~17-18; then 24 h watch, T4/T5.
- Inspector chain done: 2095, 2096, 2101, 2098 merged; open for it: 2114, 2116, 2108. Tell inspector only on real merges (inspector usage alarm).
- 21:57: 2026/2027/2028 (health metrics) labelled ready-for-agent (sonnet, medium). Nothing else changed since 21:53.

## UPDATE 2026-12-05 00:10
- Owner merge-OK card open only for PR 2115 (then merge.py 2092, tell inspector). PR 2122 and issue 2118 CLOSED (not needed: dot routes live by normal INFRA deploy).
- 2110: manual, waits for owner to run tools/owner_scripts/2091_dot_read_key.py (--check first); to-do item added; close after his result. Never run merge.py on an owner-merge PR without his card (classifier denied it once).
- PR 2124 (1848): decided a cloud 20/20 counts; CI running, watchdog starts review.
- 2040 split (Blocked by 1972, manual) + new 2126. Labels ready-for-agent added to 2116 2117 2047 2049 2080 2085 2105 2103 2088 2055. 2123 queued express.
- Game retro: issue 2120 neutral; 5 recommendations need ANSWER lines; owner to-do for the claude.ai scheduled task added.
- 796: Due 2026-12-05 03:20 on body (8 h clock), flip Sat ~17-18.
