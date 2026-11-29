# inspector state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now (29 Nov ~07:10 Israel)
- Inspector was at 175k context (limit 150k); a manual restart was offered to the owner. A fresh inspector reads this, then INSPECTOR_HANDOFF.md (top entries only).
- Role rule: talk, 1-2 command look-ups, file issues, record owner answers, edit the handoff. Code/PRs/runner -> orchestrator; reports/checks -> executor (TASK n [mode]).
- No inspector timers or crons. No automatic checkpoint exists.

## Update 2026-11-29 07:32
- #1157 conflicts after #1055 merged (new head coming). Owner gave an advance yes for the NEW head, if review and tester pass; exact words: 'i approve yes'. When the orchestrator sends the new merge-ok key: qwin.py chat-answer <key>. Old approval (b15ce2fe5ad9) is void; no Telegram confirm needed.
- #1055 merged, /console live (not tried with real keys). #873 closed.
- Rate limit: reports/executor-50.md; #1240 (cached error) first, then #1246 (express), #1247, #1248. Cached error files cleared 07:25.
- Filing issues: use tools/file.py, not raw gh issue create (repo CLAUDE.md, #956).

- 08:20 Usage: executor TASK 51 done (reports/executor-51.md), filed #1256. Owner asks deep dive: did optimisations help, why worse than last week on a bigger plan, other users of the account (JARVES). Executor TASKs 52+53 running (one combined answer); report to the owner when it arrives. Lane floor stays 2 unless the owner says 1.
- #1157 new head 3f0a13f passed T3; waiting for CI and the new merge-ok key.

- 08:30 Owner: slow down until the cause is found, 0 lanes (temporary, floor 2 suspended). Sent to the orchestrator; confirm it took effect and restore when the owner says. Week was 17% at 08:23. Asked the owner to pause the hourly AI observer cloud task. Executor first usage finding due about 09:00 (a request, no timer).

- 08:27:08 FROZEN (0 lanes) at week 17%; undo: python tools/runner/runner.py --unfreeze (via the orchestrator, when the owner says). While frozen: do NOT restart/close any control tab (no auto-restart), keep the executor alive (zero-lane measurement, reports/executor-53-zero-lanes.txt, earliest about 11:30).
- Reports: executor-51, -52, -52a done; combined 53 answer pending. #791/#1157 parked (loop stopped); no T3 PASS on 3f0a13f yet; tester running; on PASS the orchestrator sends the key -> record 'i approve yes'.

- Owner: stay paused until the review loop cause is found and can't recur. Filed #1259; executor TASK 54 (reports/executor-54.md). Do not unfreeze without the owner's word.

- Owner waits for ONE ranked list of all usage causes: executor TASK 55 (reports/executor-55.md). Post it in the inspector chat when it arrives.

- Owner 'yes' to the usage plan: frozen until zero-lane number, then ONLY #1259 (orchestrator unfreezes only that), then chain #1260 (floor 1, 0 at night) -> #1261 -> #1262 -> #1263; executor helpers Sonnet; restart control sessions once after unfreeze. Observer cloud task pause = owner's click, not confirmed.

- Owner 'yes': after the zero-lane number, orchestrator runs #1259 by hand, then #1265 (observer 3-hourly), freeze stays. Observer task: owner set Sonnet and paused it (was Opus); re-enable at every 3 h only after #1265.

- Owner wants every progress update as 'Step x/9': 1 zero-lane number, 2 #1259, 3 #1265, 4 owner sets observer 3-hourly, 5 unfreeze (owner's word) + restart control sessions, 6 #1260, 7 #1261, 8 #1262, 9 #1263.

- 08:50 #1157 advance yes RECORDED (key 0236b9ed50b0, head 3f0a13f, review + test PASS); orchestrator merges once in force.

- 09:05 Owner 'yes': zero-lane measurement dropped (watch stopped); #1259 then #1265 started by hand now. Step 1 is done/skipped; now step 2/9. Owner wants to know when to look and what to expect.

- Owner: stay FROZEN until all stability fixes are merged and he says resume. #1227 added after #1265 (screen added to its acceptance). Executor TASK 56 (Opus 5.5 high planner, reports/executor-56.md) may add/reorder; bring it to the owner as one yes.

- LATEST: #1259 merged (#1266); #1265 running by hand. Planner (reports/executor-56.md) order awaits the owner's 'yes': before resume #1260, #1261, #1262, new 'frozen starts no model runs' + 'meter sampled while frozen', #1264, 3 h frozen measurement; after resume #1265, #1263, #1227. Config override fixed. #1157 waits the owner's Telegram confirm. Inspector over usage limit: short turns; do NOT exit while frozen.

- Owner 'yes' to the planner order; new items issues/1268 issues/1269. Sent to orchestrator.

- 09:30 Owner 'yes': parallel build, serial merge (A #1260->#1261, B #1262, C #1268->#1269, D #1264). #1157 merged; Telegram removal #896 after resume.

- Merged: #1259 #1265 #1260 #1268 #1262 #1264. Left: #1261 (review), #1269 (building), then 3 h frozen measurement (stop if >= 0.45 %/h), restart control sessions once, owner says 'resume' (stop rules in reports/executor-56.md sec.5), watch 3 h. After: #1263 #1227 #896; owner sets observer to every 3 h at resume. Owner wants plan tables with hours.

- NEXT INSPECTOR: #1269 merged; left #1261 (fix) and #1264 (test fix). When both merge, make sure the 3 h frozen measurement starts (ask the executor, light task) and tell the owner; he looks about 10:15. Then restart orchestrator+executor once, owner says 'resume'. English, short, tables with Israel times.

- 10:20 #1261 + #1264 merged: ALL pre-resume fixes in. Executor TASK 57 = 3 h frozen measurement (week 18), ends about 13:20; then restart orchestrator+executor once, owner says 'resume'.

## Open threads
- #1213 150k limit merged (PR #1217) but sessions over the limit were NOT refreshed (orchestrator, inspector, 06:53 alarm to the orchestrator only). Sent to the orchestrator.
- Usage cuts: #1215 (PR #1234 conflict), #1216, #1218, #1219; governor #1220 (asked P1); monitoring #1227 (owner merge); #955 merged.
- #1228 about 50/50 game and infra (soft rule, one config number), not built.
- #1233 factory board install path (express).
- #1221 console.json missing; #1033 answered on the question page; #873 / PR #1055 waits review.
- #791 PR #1157: last review said FIX; owner merge OK comes on the head merge-ok question. #815 PR #1235 open.
- Health build issues #1222-#1226: hold until the usage cuts merge.
- learn-quest auto-merge: not before first push + branch protection (#796 step).
- GitHub App GraphQL rate limit hit again from 06:45 (#1103, #1236).

## Decisions (owner, 29 Nov)
- Context limit 150k with proof it holds. Do not break the infra: one small change at a time, switch back, real-run check.
- Herdr spaces named sw-factory and sw-factory workers. #1146 closed.
- After usage cuts: about half game, half infra; P0 and express first.

## Reports
- C:/work/Oren_study/reports/executor-46 to 49 (usage, status, audit, feature plan).

## 29 Nov 13:30
- TASK 57 frozen test PASSED: week 18 -> 18, 10:21 to about 13:20. Still FROZEN; owner has not said 'resume'.
- Open blocker: orchestrator not refreshed despite #1262. Executor TASK 59 (read-only pre-resume check) reports to the inspector.
- Filed #1278 (frozen system still sends the no-progress alarm), fix after resume.
- Proposed order after the 3 h watch, awaiting owner 'yes': #1227, #1220, #1263, then repo move #1235, #896, #1218, #1208.
- 13:40 Owner 'yes': orchestrator refreshed (ok) and told: frozen build #1279 first, then #1227 #1220 #1263 #1278 (serial merge); stop adding at week 22%; resume only on owner word, 1 lane (--lanes-mode 1 --for 3h), one-time check-ins +1h/+3h; after: #1218 #1222 #1223 (owner request on #1223).
