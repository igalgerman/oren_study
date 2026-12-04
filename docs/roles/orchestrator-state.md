# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-04 12:54
- Standing: usage brake until Sat 5 Dec 17:00 (week reset 18:00 Israel); python = C:/Users/97254/miniforge3/python.exe; merge.py only; never self-record an owner gate; never run runner.py --help; the handoff save once hung under PC load (use timeout 100).
- Merged today: 1915 1917 1953 1947 1928 1960 1964 1967 1973 1969. Auto-merge armed (not confirmed merged): 1980 (batch 1158).
- Open PRs: 1946 (weekly owner page 1084: PASS, owner said OK but gate CLOSED: no live marker card, carried card f748c3e95266 closed as stale; fix = issue 1989 P0 express; do NOT re-ask the owner). 1984 (issue 1816, owner card a580bd817299 open). 1985 (dot sync 1982, owner card 97c309b3d578 open). Run merge.py after each owner OK is recorded by the inspector.
- Dot/Slack chain: 1990 (P0 owner-order: bridge counts top-level ROY ACK/NACK/RESULT; worker running in cloud) -> then executor re-runs slack_accept.py --live for 1963 (P0, Due 2026-12-04 14:00). 1976 (P0 express: --deliver must send the live report; nobody runs --deliver until merged). 1972 owner to-do (rename script 1900 --check, reactions:read scope, dot session alive): inspector to enter as owner to-do items. 1982 dot sync + DOT_PROMPT (PR 1985). 1983 (P3 credit lane pause+one alarm). 1968 (secret scan before console card). Next extra lane: 1836.
- Parked on purpose, no owner question: 875 and 1918 (later, Due 2026-12-06 10:00), 1832/1833 (later, Due 2026-12-05 18:00), 1974 polish P3.
- Trend: 43% of reviews send work back, uniform across models (no lever found); re-check on the next daily trend line, sample FIX verdicts on Sonnet if it persists a second day.
- Lessons: false STUCK = merged PR with issue open for the live gate, or verification-only issue: strip blocked/needs-orchestrator, add Due. A plain owner_q card never opens a merge gate, only the marker card (merge_ok.ensure_item) for the head. Runner takes ISSUE numbers.
