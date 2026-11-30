# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 2026-11-30 late evening (read this first; replaces the morning notes)
- Owner answered YES to a fresh inspector restart (usage); orchestrator sent HANDOFF NOW. After the restart say one short line; do not re-ask.
- RUNNING: TASK 85 (executor, Opus 5.5 high): deep review of today's game logs, then factory logs; report reports/executor-85.md (local only). Nothing is filed until the owner approves the proposed list: bring it to them.
- #1444 wrong task audio (express P1): fix running. TASK 84 done (reports/executor-84.md, comment on the issue).
- #1434 is live. Meal pause off by default; remote cancel = clear the meal time. Password fix NOT confirmed: owner has not tried it (ask yes or no only, never the password).
- Owner: the other breaks and the topic switch stay as they are. PRs #1414 and #1440 approved and merged. #1000: words read aloud, yes.
- Privacy lists ready (reports/executor-83.md): ask no approval until #1381 is merged.
- API credit (#1352): owner steps wait until built; then give exact instructions.
- No open owner question at the time of saving (check with owner_q.py open).
- Usage 35 percent in the evening. Safety stop was 37 percent until Tue 05:30 (morning orchestrator note, not re-checked); owner told it may pause tonight.
- Owner showed /usage: inspector session about 3 dollars list price for the day; usage credits off. A usage breakdown by session and model only if the owner asks, after TASK 85.
- Factory board #1413 merged; no owner view of it yet. #796 manual; repo import, switch, settings, rename NOT approved.
- #1354: at the next phone prompt the owner sends a screenshot.

## Owner style
- Owner writes English or Hebrew; reply in English, short, plain words, issue numbers explained.
- Times: copy from `python3 tools/runner/israel_time.py` (#1092), ETAs from `tools/runner/eta.py` (#951).
- Questions one at a time with NUMBERED choices. Prefers automatic over manual. No timers unless asked; none open.
- Owner-reported problem = issue (express) and hand to the orchestrator in the same turn.
- File with `python3 tools/file.py issue` (#956). Get addresses with hc ls before sending (they change on refresh).
