# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 30 Nov ~03:48 Israel (read this first)
- RUNNER FROZEN: orchestrator ran runner.py --freeze ~29 Nov 21:35 (week 22% > 21% re-freeze limit, reports/executor-56.md sec.5). Unfreeze ONLY with the owner's yes.
- ASKED OWNER, NO ANSWER (nothing approved): (1) unfreeze? recommended: decide Mon 30 Nov 08:00; (2) may the executor find why #1300 console still gets 403 (and deploy once more if that is the cause)?
- #1300 open: executor TASK 67 result: checks 1,2 pass, check 3 HTTP 403 at 29 Nov 21:11 after deploys 20:13 and 20:23. Inferred causes (unproven): Pages secrets differ from console.json, not in Production, or uploaded after 20:23. Owner told.
- Executor restarted fresh from its handoff: get its address with hc ls before sending.
- Mode before freeze: 1 lane until Mon 30 Nov 08:00 (owner yes).
- Factory board: installed (TASK 66) but only a popup. #1233 reopened, express: must be docked, always visible, approved look, owner confirms; Opus design. Remove: sh tools/herdr/factory-board/install.sh remove (owner may ask).
- Observer: owner's claude.ai task set to every 3 h UTC :06; hourly PC backup stopped. 29 Nov 20:06 run not seen at 20:14; if owner says "check", read comments on #528.
- Usage split: #1306 filed (P1); estimate: system ~17 of 21%, unexplained ~4 (reports/executor-62.md). #1227 hooks miss inspector, sub-agents, cloud.
- Filed #1308 (owner_todo list empty on 403).
- Last seen 29 Nov ~20:25: #815 (PR #1235) blocked after 2 auto-resumes (orchestrator's). #1219 (PR #1295) held on purpose for usage. #205 question about PR #1283 is stale (merged).
- Repo move estimate told to owner: switch Tue 1 Dec at the earliest, done Wed 2 Dec; one short owner sitting. May slip due to the freeze (told).
- Planned for 29 Nov night (may not have run, frozen): #815, #1299, #879, #1301; #888 Mon early.

## Owner style
- English, short, Israel time (UTC+2; take it from `date -u`), plan table with status, issue numbers in plain words.
- Owner prefers automatic over manual: offer a CLI/agent route before hand steps.
- No timers unless the owner asks. No open timers or background watches now.
- Handoff refreshed at 30 Nov 01:48 UTC (Israel = UTC+2).
