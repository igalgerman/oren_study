# inbox state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now (2026-12-06 07:03)
- "add Acceptance lists" requests: the RUNNER only sees a heading line "## Acceptance" in the issue BODY (runner.ACCEPT_RE). Lists under a plain "Acceptance:" line or only in a comment do not count. Fix = rewrite the body with the heading (copy a comment list into the body). Done this session for: 2075 2067 2001 1997 1995 1987 1968 1945 1863 1858 1851 1848 1836 1827 1826 1825 1809 1799 2082 2081 2021 2105 2103 2088 2085 2049 2047 2127 2132 2131 2142 2185 2229 2228 2223 2354 2353 2352 2351 2350 1833 1832 2382 2381 2432 2431 2430 2441 2437 2429 2454 2533 2489 2488 2487 2473 2471 2470 2161 2162 2188.
- Batches: 2097 (2061 1987 1826), 2134 (2105 2047 2021), 2135 (2049 2085 2126 2088), 2542 (2491 2488 2429 2396 2470; 6 Dec 07:00). file.py adds a Blocked by on the batch when it names an open member: remove that line and put the batch number in the Fixes line. Leftover ready: 2471 (too big), 2481 and 2482 (open PRs). Earlier 6 Dec check: none (under 3 fitting members). batch_plan.py prints nothing; pick by hand.
- 2188 (dot helper) made a tracking epic (manual), child 2197 filed; chain 2087 -> 2189 -> 2190 -> 2191.
- Retro 2120 (closed) answered by 2171 2170 2173 2172; 1731 (missing voice) still has no Acceptance.
- PHONE PUSH requests: there is no PushNotification tool in the inbox session; answered "failed" each time (keys 81bc3d1d00f8 0026ebf80760 98d08274e8fd c9dd9b811c13 b1c66e35bb2b edc7cced1ad0 748c38f84f2f 611968d1c4e3 32f12ca8b6ab aaedd9e1490c b61af99fcb9e cf72e037bf09). Never record owner answers.

## Open questions to the owner (not answered)
- Split 1827 (6 points, too big)? Recommended yes.
- Add Blocked by 1809 and 1848 on 2081 (same flaky tests)? Recommended yes.
- Write an Acceptance list for 1731? Recommended yes.
- 2431 and 2533 had the retro issue 2125 as a blocker (a retro never closes): I removed it from both (agent decision, not KEEP).
- 2454 carries the game label though it is tooling; left as is.

## Decisions
- File through `python tools/file.py` with PYTHONUTF8=1 and the miniforge python (python3 is the broken Store alias). Add the lane label yourself.
- Reach the others with `hc send <role> ...`, no backticks in the text.
- Never record an owner answer (owner_q.py answered) myself.
- Write issue bodies with heredoc into the scratchpad, then `gh issue edit --body-file`; a long inline bash with many quotes broke once.

## Next
- Nothing pending. Waiting for the owner.
